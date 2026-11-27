import shutil
from uuid import UUID, uuid4
from sqlalchemy import select
from app.contracts import Actor, DomainError
from app.features.clips.models import ClipRevision
from app.features.clips.service import ClipService
from app.features.renders.models import RenderArtifact
from app.features.sources.models import SourceFile
from app.features.sources.service import SourceService
from app.jobs.service import Command, JobService, digest
from app.media.ffmpeg import render_media


def view(row):
    return {
        "id": str(row.id),
        "source_id": str(row.source_id),
        "source_revision_id": str(row.source_revision_id),
        "clip_id": str(row.clip_id) if row.clip_id else None,
        "clip_revision_id": str(row.clip_revision_id) if row.clip_revision_id else None,
        "job_id": str(row.job_id),
        "kind": row.kind,
        "verification": row.verification,
        "source_hash": row.source_hash,
        "document_hash": row.document_hash,
        "document": row.document,
        **row.manifest,
        "created_at": row.created_at.isoformat(),
    }


class RenderService(SourceService):
    async def original(self, session, actor, source_id, lock=False):
        source = await self.owned(session, actor, source_id, lock=lock)
        file = await session.scalar(
            select(SourceFile).where(SourceFile.source_id == source.id, SourceFile.owner_id == actor.user_id)
        )
        if source.mode != "uploaded" or not source.revision_id or not file:
            raise DomainError(409, "needs_local_file", "本机原片请在当前浏览器导出；服务器需要已上传原片")
        path = self.store.path(file.storage_key)
        if not path.is_file():
            raise DomainError(409, "media_missing", "原片文件缺失，请检查存储")
        return source, file, path

    async def plan(self, actor, clip_id, expected_revision_id):
        async with self.db.session() as session:
            clip = await ClipService(self.db, self.cfg).owned_clip(session, actor, clip_id)
            source, _, _ = await self.original(session, actor, clip.source_id)
            if clip.revision_id != expected_revision_id:
                raise DomainError(409, "clip_changed", "切片已修改，请重新检查")
            rev = await session.get(ClipRevision, clip.revision_id)
            return await JobService(self.db, self.cfg).quote(
                actor,
                Command(
                    "render",
                    source.id,
                    source.revision_id,
                    {
                        "operation": "clip",
                        "clip_id": str(clip.id),
                        "clip_revision_id": str(rev.id),
                        "document_hash": rev.document_hash,
                    },
                    guards={"clip_head": {"clip_id": str(clip.id), "revision_id": str(rev.id)}},
                ),
            )

    async def plan_preview(self, actor, source_id, start_ms):
        async with self.db.session() as session:
            source, _, _ = await self.original(session, actor, source_id)
            if not 0 <= start_ms < (source.duration_ms or 0):
                raise DomainError(422, "preview_range", "预览时间无效")
            end = min(source.duration_ms, start_ms + 60000)
            doc = {
                "source_id": str(source.id),
                "range": {"start_ms": start_ms, "end_ms": end},
                "ratio": "original",
                "crop_center": {"x": 0.5, "y": 0.5},
                "cover_ms": start_ms,
                "cover_text": "",
                "burn_subtitles": False,
                "cues": [],
                "title": "兼容预览",
            }
            return await JobService(self.db, self.cfg).quote(
                actor,
                Command(
                    "render",
                    source.id,
                    source.revision_id,
                    {"operation": "preview", "document": doc, "document_hash": digest(doc)},
                ),
            )

    async def owned_artifact(self, session, actor, artifact_id):
        row = await session.scalar(
            select(RenderArtifact).where(
                RenderArtifact.id == artifact_id, RenderArtifact.owner_id == actor.user_id
            )
        )
        if not row:
            raise DomainError(404, "artifact_not_found", "产物不存在")
        return row

    async def get(self, actor, artifact_id):
        async with self.db.session() as session:
            return view(await self.owned_artifact(session, actor, artifact_id))

    async def file(self, actor, artifact_id, filename):
        async with self.db.session() as session:
            row = await self.owned_artifact(session, actor, artifact_id)
            if filename not in row.manifest["files"]:
                raise DomainError(404, "file_not_found", "文件不存在")
            path = self.store.path(row.storage_key + "/" + filename)
            if not path.is_file():
                raise DomainError(409, "artifact_missing", "产物文件缺失，请重新渲染")
            return path, {
                "video.mp4": "video/mp4",
                "cover.png": "image/png",
                "subtitles.srt": "text/plain; charset=utf-8",
                "subtitles.vtt": "text/vtt; charset=utf-8",
            }[filename]

    async def preview(self, actor, source_id, start_ms):
        async with self.db.session() as session:
            source = await self.owned(session, actor, source_id)
            rows = await session.scalars(
                select(RenderArtifact)
                .where(
                    RenderArtifact.owner_id == actor.user_id,
                    RenderArtifact.source_id == source.id,
                    RenderArtifact.source_revision_id == source.revision_id,
                    RenderArtifact.kind == "preview",
                )
                .order_by(RenderArtifact.created_at.desc())
                .limit(100)
            )
            found = next(
                (
                    r
                    for r in rows
                    if r.document["range"]["start_ms"] <= start_ms < r.document["range"]["end_ms"]
                ),
                None,
            )
            if not found:
                raise DomainError(404, "preview_not_found", "此时间还没有兼容预览")
            return view(found)

    async def render(self, context, command):
        jobs = context.service
        lease = context.lease
        async with self.db.session() as session:
            job = await jobs.check_lease(session, lease)
            actor = Actor(job.owner_id)
            if job.cancel_requested:
                raise DomainError(409, "cancelled", "任务已取消")
            # Checkpoint survives worker exit after publication: never duplicate successful output.
            existing = await session.scalar(
                select(RenderArtifact).where(
                    RenderArtifact.job_id == job.id, RenderArtifact.owner_id == actor.user_id
                )
            )
            if existing:
                return {"artifact_id": str(existing.id), "verification": existing.verification}
            source, file, path = await self.original(session, actor, UUID(command["source_id"]))
            if str(source.revision_id) != command["source_revision_id"]:
                raise DomainError(409, "source_changed", "原始内容已变更")
            payload = command["payload"]
            clip_id = UUID(payload["clip_id"]) if payload["operation"] == "clip" else None
            revision_id = UUID(payload["clip_revision_id"]) if clip_id else None
            if clip_id:
                await ClipService(self.db, self.cfg).owned_clip(session, actor, clip_id)
                rev = await session.get(ClipRevision, revision_id)
                if not rev or rev.clip_id != clip_id or rev.document_hash != payload["document_hash"]:
                    raise DomainError(409, "clip_changed", "渲染配方不一致")
                doc = rev.document
            else:
                doc = payload["document"]
            info = source.media_info
            source_hash = file.sha256
            source_revision_id = source.revision_id
        artifact_id = uuid4()
        key = f"artifacts/{actor.user_id}/{artifact_id}"
        output = self.store.path(key)

        async def check():
            async with self.db.session() as session:
                current = await jobs.check_lease(session, lease)
                if current.cancel_requested:
                    raise DomainError(409, "cancelled", "任务已取消")

        try:
            manifest = await render_media(path, doc, info, output, self.cfg, cancel_check=check)
            async with self.db.session() as session:
                job = await jobs.check_lease(session, lease)
                if job.cancel_requested:
                    raise DomainError(409, "cancelled", "任务已取消")
                source = await self.owned(session, actor, source.id, lock=True)
                if source.revision_id != source_revision_id:
                    raise DomainError(409, "source_changed", "原始内容已变更")
                row = RenderArtifact(
                    id=artifact_id,
                    owner_id=actor.user_id,
                    source_id=source.id,
                    source_revision_id=source_revision_id,
                    clip_id=clip_id,
                    clip_revision_id=revision_id,
                    job_id=job.id,
                    kind=payload["operation"],
                    verification="server_decoded",
                    storage_key=key,
                    source_hash=source_hash,
                    document_hash=payload["document_hash"],
                    document=doc,
                    manifest=manifest,
                )
                session.add(row)
                await session.flush()
                adopted = False
                if clip_id:
                    record = await ClipService(self.db, self.cfg).record_output(
                        actor, clip_id, revision_id, "render", {"artifact_id": str(row.id)}, session
                    )
                    adopted = record["adopted"]
                result = {"artifact_id": str(row.id), "verification": "server_decoded", "adopted": adopted}
                job.result = result
                jobs.event(
                    session, job, "artifact_verified", {"artifact_id": str(row.id), "adopted": adopted}
                )
            return result
        except BaseException:
            # A commit may be durable even when its acknowledgement was lost.
            # Preserve files when persistence is confirmed or cannot be determined;
            # only a confirmed absent row permits cleanup. Orphans are private.
            keep_files = True
            try:
                async with self.db.session() as session:
                    keep_files = await session.get(RenderArtifact, artifact_id) is not None
            except BaseException:
                pass
            if not keep_files and output.is_dir():
                shutil.rmtree(output)
            raise
