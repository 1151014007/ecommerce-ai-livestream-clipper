import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from uuid import UUID, uuid4
from zipfile import ZipFile, ZIP_STORED
from sqlalchemy import String, cast, func, select
from app.contracts import Actor, DomainError
from app.features.clips.service import view as clip_view
from app.features.exports.approval import ApprovalService
from app.features.exports.manifest import (
    MAX_PACKAGE_BYTES,
    LimitedZipSink,
    file_hash,
    metadata_files,
    safe_archive_path,
)
from app.features.exports.models import Export
from app.features.sources.service import SourceService
from app.jobs.service import Command, JobService
from app.jobs.worker import TaskResult


def view(row):
    return {
        "id": str(row.id),
        "source_id": str(row.source_id),
        "job_id": str(row.job_id),
        "state": row.state,
        "sha256": row.sha256,
        "size_bytes": row.size_bytes,
        "manifest": row.manifest,
        "created_at": row.created_at.isoformat(),
    }


class ExportService(SourceService):
    async def owned_export(self, session, actor, export_id):
        row = await session.scalar(
            select(Export).where(Export.id == export_id, Export.owner_id == actor.user_id)
        )
        if not row:
            raise DomainError(404, "export_not_found", "交付包不存在")
        return row

    async def get(self, actor, export_id):
        async with self.db.session() as session:
            return view(await self.owned_export(session, actor, export_id))

    async def list(self, actor, offset=0, limit=50, q=""):
        async with self.db.session() as session:
            cond = Export.owner_id == actor.user_id
            if q:
                cond = cond & cast(Export.manifest["completed"], String).icontains(q, autoescape=True)
            total = await session.scalar(select(func.count()).select_from(Export).where(cond))
            rows = await session.scalars(
                select(Export).where(cond).order_by(Export.created_at.desc()).offset(offset).limit(limit)
            )
            return {"items": [view(r) for r in rows], "total": total, "offset": offset, "limit": limit}

    async def file(self, actor, export_id):
        async with self.db.session() as session:
            row = await self.owned_export(session, actor, export_id)
            path = self.store.path(row.storage_key)
            if not path.is_file():
                raise DomainError(409, "export_missing", "交付包文件缺失，请检查存储或备份")
            return path

    async def plan(self, actor, approval_ids):
        service = ApprovalService(self.db, self.cfg)
        contexts = []
        clips = set()
        source = None
        estimated = 0
        async with self.db.session() as session:
            for approval_id in approval_ids:
                approval, context = await service.validate(session, actor, approval_id)
                if context["clip"].id in clips:
                    raise DomainError(422, "duplicate_clip", "同一切片在一个包中只能出现一次")
                clips.add(context["clip"].id)
                if source and source.id != context["source"].id:
                    raise DomainError(422, "package_source", "每个内容包请选择同一场录像的片段")
                source = context["source"]
                contexts.append(context)
                estimated += sum(v["size_bytes"] for v in context["artifact"].manifest["files"].values())
                estimated += sum(
                    len(v)
                    for v in metadata_files(
                        clip_view(context["clip"], context["revision"]), source.rights
                    ).values()
                )
            if not contexts or len(contexts) > 10:
                raise DomainError(422, "package_count", "每批需要1到10条已审核片段")
            if estimated > MAX_PACKAGE_BYTES:
                raise DomainError(413, "package_too_large", "内容包超过250 MiB，请减少片段")
            for context in contexts:
                await service.files(context)
            source_id, revision_id = source.id, source.revision_id
        ids = [str(value) for value in approval_ids]
        return await JobService(self.db, self.cfg).quote(
            actor,
            Command("package", source_id, revision_id, {"approval_ids": ids}, 0, {"export_approvals": ids}),
        )

    async def build(self, context, command):
        jobs = context.service
        lease = context.lease
        approvals = ApprovalService(self.db, self.cfg)
        async with self.db.session() as session:
            job = await jobs.check_lease(session, lease)
            actor = Actor(job.owner_id)
            if job.cancel_requested:
                raise DomainError(409, "cancelled", "任务已取消")
            existing = await session.scalar(
                select(Export).where(Export.job_id == job.id, Export.owner_id == actor.user_id)
            )
            if existing:
                if not self.store.path(existing.storage_key).is_file():
                    raise DomainError(409, "export_missing", "已生成的交付包文件缺失")
                return TaskResult(existing.state, {"export_id": str(existing.id)})
            source = await self.owned(session, actor, job.source_id)
            if str(source.revision_id) != command["source_revision_id"]:
                raise DomainError(409, "source_changed", "原始内容已变更")
            prepared = []
            failed = []
            seen = set()
            for value in command["payload"]["approval_ids"]:
                approval, item = await approvals.validate(session, actor, UUID(value))
                if item["source"].id != source.id or item["clip"].id in seen:
                    raise DomainError(409, "package_inputs", "交付包输入不一致")
                seen.add(item["clip"].id)
                try:
                    paths = await approvals.files(item)
                except DomainError as error:
                    if error.code not in {"artifact_missing", "artifact_integrity"}:
                        raise
                    failed.append(
                        {
                            "clip_id": str(item["clip"].id),
                            "approval_id": str(approval.id),
                            "code": error.code,
                            "message": error.message,
                        }
                    )
                    continue
                prepared.append((approval, item, paths))
            if not prepared:
                raise DomainError(409, "no_package_items", "没有可打包的已核验片段")

        async def check():
            async with self.db.session() as session:
                current = await jobs.check_lease(session, lease)
                if current.cancel_requested:
                    raise DomainError(409, "cancelled", "任务已取消")

        export_id = uuid4()
        key = f"exports/{actor.user_id}/{export_id}/content.zip"
        target = self.store.path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(".tmp-" + uuid4().hex[:16] + ".zip")
        completed = []
        try:
            with temp.open("xb") as raw:
                sink = LimitedZipSink(raw)
                with ZipFile(sink, "w", compression=ZIP_STORED, allowZip64=False) as archive:
                    for approval, item, paths in prepared:
                        clip = clip_view(item["clip"], item["revision"])
                        directory = "clip-" + clip["id"]
                        facts = []
                        files = {**paths, **metadata_files(clip, approval.snapshot["source_rights"])}
                        for name, input_data in files.items():
                            await check()
                            path = safe_archive_path(directory + "/" + name)
                            hasher = hashlib.sha256()
                            size = 0
                            with archive.open(path, "w") as out:
                                if isinstance(input_data, bytes):
                                    out.write(input_data)
                                    hasher.update(input_data)
                                    size = len(input_data)
                                else:
                                    with input_data.open("rb") as file:
                                        while block := file.read(1024**2):
                                            await check()
                                            out.write(block)
                                            hasher.update(block)
                                            size += len(block)
                            actual = {"sha256": hasher.hexdigest(), "size_bytes": size}
                            if (
                                name in item["artifact"].manifest["files"]
                                and actual != item["artifact"].manifest["files"][name]
                            ):
                                raise DomainError(
                                    409, "artifact_changed", "打包期间成片文件发生变化，未发布内容包"
                                )
                            facts.append({"path": path, **actual})
                        completed.append(
                            {
                                "clip_id": clip["id"],
                                "revision_id": clip["revision_id"],
                                "revision_hash": clip["document_hash"],
                                "title": clip["document"]["title"],
                                "source_id": str(source.id),
                                "source_sha256": approval.source_hash,
                                "source_range": clip["document"]["range"],
                                "source_rights": approval.snapshot["source_rights"],
                                "product": approval.snapshot["product"],
                                "artifact_id": str(approval.artifact_id),
                                "approval_id": str(approval.id),
                                "verification": "server_decoded",
                                "source_verification": approval.snapshot["source_verification"],
                                "encoding": approval.snapshot["encoding"],
                                "files": facts,
                            }
                        )
                    state = "partial_failed" if failed else "succeeded"
                    manifest = {
                        "schema": "live-clip-package/v1",
                        "origin": "server",
                        "state": state,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "completed": completed,
                        "failed": failed,
                        "note": "媒体解码核验与来源核验分别记录；本机原片未上传时，来源指纹由浏览器报告并经操作者确认。",
                    }
                    archive.writestr(
                        "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf8")
                    )
            facts = await asyncio.to_thread(file_hash, temp)
            await check()
            async with self.db.session() as session:
                job = await jobs.check_lease(session, lease)
                if job.cancel_requested:
                    raise DomainError(409, "cancelled", "任务已取消")
                for approval, _, _ in prepared:
                    await approvals.validate(session, actor, approval.id, lock=True)
                os.replace(temp, target)
                row = Export(
                    id=export_id,
                    owner_id=actor.user_id,
                    source_id=source.id,
                    job_id=job.id,
                    state=state,
                    storage_key=key,
                    sha256=facts["sha256"],
                    size_bytes=facts["size_bytes"],
                    manifest=manifest,
                )
                session.add(row)
                await session.flush()
                job.result = {"export_id": str(row.id), "completed": len(completed), "failed": len(failed)}
                jobs.event(
                    session, job, "package_verified", {"completed": len(completed), "failed": len(failed)}
                )
                result = dict(job.result)
            return TaskResult(state, result)
        except BaseException:
            keep = True
            try:
                async with self.db.session() as session:
                    keep = await session.get(Export, export_id) is not None
            except BaseException:
                pass
            if not keep:
                target.unlink(missing_ok=True)
            raise
        finally:
            temp.unlink(missing_ok=True)
