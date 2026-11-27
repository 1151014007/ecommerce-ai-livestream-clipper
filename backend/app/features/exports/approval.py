import asyncio
from uuid import UUID
from sqlalchemy import select
from app.contracts import DomainError
from app.features.clips.models import Clip, ClipRevision
from app.features.clips.service import ClipService, view as clip_view
from app.features.exports.models import ClipApproval
from app.features.exports.manifest import file_hash
from app.features.products.models import Product
from app.features.products.service import public_product
from app.features.renders.models import RenderArtifact
from app.features.renders.service import view as artifact_view
from app.features.sources.models import SourceFile
from app.features.sources.service import SourceService, public_source
from app.jobs.service import digest

RENDER_FILES = {"video.mp4", "cover.png", "subtitles.srt", "subtitles.vtt"}


def review_digest(context):
    source, clip, rev, artifact = (context[k] for k in ("source", "clip", "revision", "artifact"))
    return digest(
        {
            "clip_id": str(clip.id),
            "revision_id": str(rev.id),
            "artifact_id": str(artifact.id),
            "document_hash": rev.document_hash,
            "source_hash": source.sha256,
            "rights_hash": context["rights_hash"],
            "product_hash": context["product_hash"],
            "manifest": artifact.manifest,
        }
    )


def public_approval(row, current=True):
    return {
        "id": str(row.id),
        "source_id": str(row.source_id),
        "clip_id": str(row.clip_id),
        "clip_revision_id": str(row.clip_revision_id),
        "artifact_id": str(row.artifact_id),
        "document_hash": row.document_hash,
        "source_hash": row.source_hash,
        "current": current,
        **row.snapshot,
        "created_at": row.created_at.isoformat(),
    }


class ApprovalService(SourceService):
    async def context(self, session, actor, clip_id, revision_id, artifact_id, *, lock=False):
        # Read only the source ID first; avoid caching an unlocked Clip entity.
        source_id = await session.scalar(
            select(Clip.source_id).where(Clip.id == clip_id, Clip.owner_id == actor.user_id)
        )
        if not source_id:
            raise DomainError(404, "clip_not_found", "切片不存在")
        source = await self.owned(session, actor, source_id, lock=lock)
        clip = await ClipService(self.db, self.cfg).owned_clip(session, actor, clip_id, lock=lock)
        if clip.revision_id != revision_id:
            raise DomainError(409, "approval_outdated", "切片已修改，需要重新审核")
        rev = await session.get(ClipRevision, revision_id)
        artifact = await session.scalar(
            select(RenderArtifact).where(
                RenderArtifact.id == artifact_id,
                RenderArtifact.owner_id == actor.user_id,
            )
        )
        if not artifact:
            raise DomainError(404, "artifact_not_found", "成片不存在")
        if artifact.clip_id != clip.id or artifact.clip_revision_id != rev.id:
            raise DomainError(409, "artifact_outdated", "成片不属于当前切片版本")
        if (
            artifact.kind not in {"clip", "verified_upload"}
            or artifact.verification != "server_decoded"
            or artifact.document_hash != rev.document_hash
            or artifact.source_hash != source.sha256
        ):
            raise DomainError(409, "artifact_mismatch", "成片与当前版本或原片不一致")
        if not RENDER_FILES <= set(artifact.manifest.get("files", {})):
            raise DomainError(409, "artifact_incomplete", "成片文件不完整")
        if source.rights.get("status") not in {"self_owned", "license_checked"}:
            raise DomainError(409, "rights_review_required", "请先核对录像使用权")
        if source.rights.get("status") == "license_checked" and not all(
            source.rights.get(key) for key in ("author", "source_url", "license")
        ):
            raise DomainError(409, "rights_evidence_required", "授权素材需要作者、公开来源与许可信息")
        if source.mode == "uploaded":
            original = await session.scalar(
                select(SourceFile).where(
                    SourceFile.source_id == source.id, SourceFile.owner_id == actor.user_id
                )
            )
            if not original or not self.store.path(original.storage_key).is_file():
                raise DomainError(409, "original_missing", "原片文件缺失，请检查存储")
        product = None
        if rev.document.get("product_id"):
            query = select(Product).where(
                Product.id == UUID(rev.document["product_id"]),
                Product.source_id == source.id,
                Product.owner_id == actor.user_id,
            )
            if lock:
                query = query.with_for_update()
            row = await session.scalar(query)
            if (
                not row
                or not row.confirmed
                or row.archived
                or str(row.transcript_revision_id) != rev.document.get("transcript_revision_id")
                or not set(rev.document["segment_ids"]) <= set(row.segment_ids)
            ):
                raise DomainError(409, "product_review_required", "商品资料或台词关联已经变化，请重新确认")
            product = public_product(row)
        return {
            "source": source,
            "clip": clip,
            "revision": rev,
            "artifact": artifact,
            "product": product,
            "rights_hash": digest({"version": source.rights_version, "rights": source.rights}),
            "product_hash": digest(product),
        }

    async def files(self, context, *, integrity=True):
        artifact = context["artifact"]
        paths = {}
        for name in sorted(RENDER_FILES):
            path = self.store.path(artifact.storage_key + "/" + name)
            if not path.is_file():
                raise DomainError(409, "artifact_missing", "成片文件缺失，请重新渲染")
            if integrity and await asyncio.to_thread(file_hash, path) != artifact.manifest["files"][name]:
                raise DomainError(409, "artifact_integrity", "成片文件校验不一致，请重新渲染")
            paths[name] = path
        return paths

    async def approve(self, actor, clip_id, body):
        if not body.reviewed_content or not body.reviewed_rights:
            raise DomainError(409, "review_required", "请确认已核对内容与使用权")
        async with self.db.session() as session:
            context = await self.context(
                session, actor, clip_id, body.expected_revision_id, body.artifact_id, lock=True
            )
            await self.files(context)
            if body.review_digest != review_digest(context):
                raise DomainError(409, "review_changed", "审核信息已经变化，请重新核对后确认")
            source, clip, rev, artifact = (context[k] for k in ("source", "clip", "revision", "artifact"))
            level = artifact.manifest.get(
                "source_verification", "server_decoded" if source.mode == "uploaded" else "client_reported"
            )
            encoding = artifact.manifest.get("encoding", "exact_h264_aac")
            if level == "client_reported" and not body.acknowledge_client_source:
                raise DomainError(
                    409, "client_source_ack_required", "本机原片的来源哈希由浏览器报告，请核对并确认"
                )
            if encoding == "fast_copy" and not body.acknowledge_approximate:
                raise DomainError(
                    409, "approximate_cut_ack_required", "快速复制切点受关键帧影响，请先试听并确认"
                )
            snapshot = {
                "title": rev.document["title"],
                "number": rev.number,
                "source_rights": source.rights,
                "rights_version": source.rights_version,
                "product": context["product"],
                "verification": "server_decoded",
                "source_verification": level,
                "encoding": encoding,
                "review": body.model_dump(mode="json"),
            }
            fingerprint = digest(
                {
                    "clip": str(clip.id),
                    "revision": str(rev.id),
                    "artifact": str(artifact.id),
                    "source_hash": source.sha256,
                    "rights": context["rights_hash"],
                    "product": context["product_hash"],
                    "review": snapshot["review"],
                }
            )
            existing = await session.scalar(
                select(ClipApproval).where(
                    ClipApproval.owner_id == actor.user_id, ClipApproval.input_hash == fingerprint
                )
            )
            if existing:
                return public_approval(existing)
            row = ClipApproval(
                owner_id=actor.user_id,
                source_id=source.id,
                clip_id=clip.id,
                clip_revision_id=rev.id,
                artifact_id=artifact.id,
                document_hash=rev.document_hash,
                source_hash=source.sha256,
                rights_hash=context["rights_hash"],
                product_hash=context["product_hash"],
                input_hash=fingerprint,
                snapshot=snapshot,
            )
            session.add(row)
            await session.flush()
            clip.approved_revision_id = rev.id
            return public_approval(row)

    async def validate(self, session, actor, approval_id, *, lock=False, integrity=False):
        approval = await session.scalar(
            select(ClipApproval).where(ClipApproval.id == approval_id, ClipApproval.owner_id == actor.user_id)
        )
        if not approval:
            raise DomainError(404, "approval_not_found", "审核记录不存在")
        context = await self.context(
            session, actor, approval.clip_id, approval.clip_revision_id, approval.artifact_id, lock=lock
        )
        if (
            context["revision"].document_hash != approval.document_hash
            or context["source"].sha256 != approval.source_hash
            or context["rights_hash"] != approval.rights_hash
            or context["product_hash"] != approval.product_hash
        ):
            raise DomainError(409, "approval_outdated", "内容、授权或商品资料已变更，请重新审核")
        if integrity:
            await self.files(context)
        return approval, context

    async def list(self, actor, source_id=None, clip_id=None):
        async with self.db.session() as session:
            conditions = [ClipApproval.owner_id == actor.user_id]
            if source_id:
                await self.owned(session, actor, source_id)
                conditions.append(ClipApproval.source_id == source_id)
            if clip_id:
                conditions.append(ClipApproval.clip_id == clip_id)
            rows = list(
                await session.scalars(
                    select(ClipApproval)
                    .where(*conditions)
                    .order_by(ClipApproval.created_at.desc())
                    .limit(100)
                )
            )
            items = []
            for row in rows:
                try:
                    await self.validate(session, actor, row.id)
                    current = True
                except DomainError:
                    current = False
                items.append(public_approval(row, current))
            return {"items": items}

    async def inspect(self, actor, clip_id):
        async with self.db.session() as session:
            clip = await ClipService(self.db, self.cfg).owned_clip(session, actor, clip_id)
            rev = await session.get(ClipRevision, clip.revision_id)
            source = await self.owned(session, actor, clip.source_id)
            artifact = (
                await session.scalar(
                    select(RenderArtifact).where(
                        RenderArtifact.id == clip.active_render_id, RenderArtifact.owner_id == actor.user_id
                    )
                )
                if clip.active_render_id
                else None
            )
            blocked = []
            summary_digest = None
            if artifact:
                try:
                    context = await self.context(session, actor, clip.id, rev.id, artifact.id)
                    await self.files(context, integrity=False)
                    summary_digest = review_digest(context)
                except DomainError as error:
                    blocked.append({"code": error.code, "message": error.message})
            else:
                blocked.append(
                    {"code": "render_required", "message": "先渲染当前版本，或上传本机成片进行解码核验"}
                )
            return {
                "clip": clip_view(clip, rev),
                "source": public_source(source),
                "artifact": artifact_view(artifact) if artifact else None,
                "blocking": blocked,
                "review_digest": summary_digest,
                "rights_review_required": source.rights.get("status") == "review_needed",
            }
