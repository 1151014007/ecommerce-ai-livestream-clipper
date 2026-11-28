import asyncio
import hashlib
import json
import math
import os
from uuid import UUID, uuid4

from sqlalchemy import func, select, update

from app.contracts import Actor, DomainError
from app.features.sources.models import Source, SourceFile, SourceRevision, Upload, UploadPart
from app.features.sources.store import PrivateStore
from app.media.probe import probe


def public_source(item):
    return {
        "id": str(item.id),
        "name": item.name,
        "mode": item.mode,
        "filename": item.filename,
        "revision": item.revision,
        "revision_id": str(item.revision_id) if item.revision_id else None,
        "duration_ms": item.duration_ms,
        "size_bytes": item.size_bytes,
        "sha256": item.sha256,
        "metadata": item.media_info,
        "rights": item.rights,
        "verification": "server_decoded"
        if item.mode == "uploaded" and item.revision_id
        else "client_reported"
        if item.mode == "local"
        else "pending",
        "created_at": item.created_at.isoformat(),
        "rights_version": item.rights_version,
    }


class SourceService:
    def __init__(self, db, cfg):
        self.db, self.cfg, self.store = db, cfg, PrivateStore(cfg.media_root)

    async def update_rights(self, actor, source_id, body):
        async with self.db.session() as session:
            source = await self.owned(session, actor, source_id, lock=True)
            if source.rights_version != body.expected_rights_version:
                raise DomainError(409, "rights_changed", "使用权资料已变更，请刷新后重试")
            source.rights = body.rights.model_dump()
            source.rights_version += 1
            from app.features.clips.models import Clip

            await session.execute(
                update(Clip)
                .where(Clip.source_id == source.id, Clip.owner_id == actor.user_id)
                .values(approved_revision_id=None)
            )
            return public_source(source)

    async def owned(self, session, actor: Actor, source_id: UUID, lock=False):
        stmt = select(Source).where(Source.id == source_id, Source.owner_id == actor.user_id)
        if lock:
            stmt = stmt.with_for_update()
        item = await session.scalar(stmt)
        if item is None:
            raise DomainError(404, "source_not_found", "直播记录不存在")
        return item

    async def create(self, actor, body):
        async with self.db.session() as session:
            item = Source(
                owner_id=actor.user_id,
                name=body.name.strip(),
                mode=body.mode,
                filename=body.filename,
                rights=body.rights.model_dump(),
                duration_ms=body.duration_ms,
                size_bytes=body.size_bytes,
                sha256=body.sha256,
            )
            session.add(item)
            await session.flush()
            return public_source(item)

    async def get(self, actor, source_id):
        async with self.db.session() as session:
            return public_source(await self.owned(session, actor, source_id))

    async def list(self, actor, q, offset, limit):
        async with self.db.session() as session:
            cond = [Source.owner_id == actor.user_id]
            if q:
                cond.append(Source.name.icontains(q, autoescape=True))
            total = await session.scalar(select(func.count()).select_from(Source).where(*cond))
            items = await session.scalars(
                select(Source)
                .where(*cond)
                .order_by(Source.created_at.desc(), Source.id)
                .offset(offset)
                .limit(limit)
            )
            return {
                "items": [public_source(item) for item in items],
                "total": total,
                "offset": offset,
                "limit": limit,
            }

    @staticmethod
    def upload_view(up, parts):
        return {
            "id": str(up.id),
            "source_id": str(up.source_id),
            "state": up.state,
            "part_size": up.part_size,
            "parts": math.ceil(up.size_bytes / up.part_size),
            "received": [{"index": p.index, "sha256": p.sha256, "size_bytes": p.size_bytes} for p in parts],
        }

    async def init_upload(self, actor, source_id, body):
        async with self.db.session() as session:
            item = await self.owned(session, actor, source_id, lock=True)
            if item.mode != "uploaded" or item.revision != body.expected_revision or item.revision_id:
                raise DomainError(409, "source_changed", "直播记录已变更，请刷新")
            if item.sha256 and (item.sha256 != body.sha256 or item.size_bytes != body.size_bytes):
                raise DomainError(409, "hash_conflict", "请重新选择此上传会话的原文件")
            item.sha256, item.size_bytes = body.sha256, body.size_bytes
            # Reopening the same file resumes its original session.
            up = await session.scalar(
                select(Upload)
                .where(
                    Upload.source_id == item.id,
                    Upload.sha256 == body.sha256,
                    Upload.size_bytes == body.size_bytes,
                    Upload.base_revision == item.revision,
                )
                .order_by(Upload.id)
            )
            if up is None:
                up = Upload(
                    owner_id=actor.user_id,
                    source_id=item.id,
                    base_revision=item.revision,
                    size_bytes=body.size_bytes,
                    sha256=body.sha256,
                )
                session.add(up)
                await session.flush()
            parts = await session.scalars(
                select(UploadPart).where(UploadPart.upload_id == up.id).order_by(UploadPart.index)
            )
            return self.upload_view(up, parts)

    async def owned_upload(self, session, actor, upload_id, lock=False):
        stmt = select(Upload).where(Upload.id == upload_id, Upload.owner_id == actor.user_id)
        if lock:
            stmt = stmt.with_for_update()
        up = await session.scalar(stmt)
        if up is None:
            raise DomainError(404, "upload_not_found", "上传会话不存在")
        return up

    async def upload_status(self, actor, upload_id):
        async with self.db.session() as session:
            up = await self.owned_upload(session, actor, upload_id)
            parts = await session.scalars(
                select(UploadPart).where(UploadPart.upload_id == up.id).order_by(UploadPart.index)
            )
            return self.upload_view(up, parts)

    async def part(self, actor, upload_id, index, request):
        # Check owner before accepting bytes. Lock keeps concurrent retransmission atomic.
        async with self.db.session() as session:
            up = await self.owned_upload(session, actor, upload_id, lock=True)
            count = math.ceil(up.size_bytes / up.part_size)
            if index < 0 or index >= count:
                raise DomainError(422, "invalid_part", "分块编号不正确")
            expected = min(up.part_size, up.size_bytes - index * up.part_size)
            chunks, length = [], 0
            async for chunk in request.stream():
                length += len(chunk)
                if length > expected or length > 8 * 1024**2:
                    raise DomainError(413, "part_too_large", "上传分块超过限制")
                chunks.append(chunk)
            if length != expected:
                raise DomainError(422, "part_length", "上传分块不完整")
            data = b"".join(chunks)  # at most one 4 MiB part, never an entire video
            digest = hashlib.sha256(data).hexdigest()
            old = await session.get(UploadPart, (up.id, index))
            if old:
                if old.sha256 != digest:
                    raise DomainError(409, "part_conflict", "相同分块内容不一致，请重新选择原文件")
                return {"index": index, "sha256": digest, "size_bytes": length}
            if up.state != "open":
                raise DomainError(409, "upload_closed", "上传会话已完成")
            key = f"uploads/{actor.user_id}/{up.id}/{index}.part"
            await asyncio.to_thread(self.store.write, key, data)
            session.add(
                UploadPart(upload_id=up.id, index=index, size_bytes=length, sha256=digest, storage_key=key)
            )
            return {"index": index, "sha256": digest, "size_bytes": length}

    def assemble(self, parts, target):
        digest, size = hashlib.sha256(), 0
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as out:
            for part in parts:
                with self.store.path(part.storage_key).open("rb") as file:
                    while data := file.read(1024**2):
                        out.write(data)
                        digest.update(data)
                        size += len(data)
        return digest.hexdigest(), size

    async def complete(self, actor, upload_id, body):
        async with self.db.session() as session:
            up = await self.owned_upload(session, actor, upload_id, lock=True)
            item = await self.owned(session, actor, up.source_id, lock=True)
            if body.sha256 != up.sha256:
                raise DomainError(409, "hash_conflict", "文件指纹不一致")
            if up.state == "completed":
                return public_source(item)
            if item.revision != up.base_revision:
                raise DomainError(409, "source_changed", "直播记录已变更，请刷新")
            parts = list(
                await session.scalars(
                    select(UploadPart).where(UploadPart.upload_id == up.id).order_by(UploadPart.index)
                )
            )
            if len(parts) != math.ceil(up.size_bytes / up.part_size):
                raise DomainError(409, "upload_incomplete", "仍有未上传的分块")
            extension = item.filename.rsplit(".", 1)[-1].lower()
            key = f"sources/{actor.user_id}/{item.id}/{uuid4().hex}.{extension}"
            target = self.store.path(key)
            temp = target.with_suffix(".tmp")
            try:
                digest, size = await asyncio.to_thread(self.assemble, parts, temp)
                if digest != up.sha256 or size != up.size_bytes:
                    raise DomainError(409, "hash_conflict", "文件校验失败，请重新上传")
                info = await probe(temp, self.cfg, extension=extension)
                if info["duration_ms"] > 30 * 60 * 1000:
                    raise DomainError(413, "duration_limit", "原视频上传上限为 30 分钟；请使用本机模式")
                # A decoded frame confirms the stream is more than a forged container header.
                process = await asyncio.create_subprocess_exec(
                    self.cfg.ffmpeg_bin,
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "file,pipe",
                    "-f",
                    {"mp4": "mov", "mov": "mov", "mkv": "matroska", "webm": "matroska"}[extension],
                    "-i",
                    str(temp),
                    "-frames:v",
                    "1",
                    "-f",
                    "null",
                    "-",
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                try:
                    await asyncio.wait_for(process.wait(), 30)
                except (TimeoutError, asyncio.CancelledError):
                    process.kill()
                    await process.wait()
                    raise DomainError(422, "decode_failed", "媒体解码超时") from None
                if process.returncode:
                    raise DomainError(422, "decode_failed", "视频无法解码")
                await asyncio.to_thread(os.replace, temp, target)
                item.duration_ms, item.size_bytes, item.sha256, item.media_info = (
                    info["duration_ms"],
                    size,
                    digest,
                    info,
                )
                item.revision += 1
                revision = SourceRevision(
                    source_id=item.id,
                    owner_id=actor.user_id,
                    number=item.revision,
                    manifest={"file_sha256": digest, "size_bytes": size, "metadata": info},
                    input_hash=hashlib.sha256(
                        json.dumps({"sha256": digest, "metadata": info}, sort_keys=True).encode()
                    ).hexdigest(),
                )
                session.add(revision)
                await session.flush()
                item.revision_id, up.completed_revision_id, up.state = revision.id, revision.id, "completed"
                session.add(
                    SourceFile(
                        source_id=item.id,
                        owner_id=actor.user_id,
                        storage_key=key,
                        sha256=digest,
                        size_bytes=size,
                        mime={
                            "mp4": "video/mp4",
                            "mov": "video/quicktime",
                            "webm": "video/webm",
                            "mkv": "video/x-matroska",
                        }[extension],
                    )
                )
                await session.flush()
                return public_source(item)
            finally:
                temp.unlink(missing_ok=True)

    async def media(self, actor, source_id):
        async with self.db.session() as session:
            item = await self.owned(session, actor, source_id)
            file = await session.scalar(
                select(SourceFile).where(
                    SourceFile.source_id == item.id, SourceFile.owner_id == actor.user_id
                )
            )
            if item.mode != "uploaded" or not item.revision_id or file is None:
                raise DomainError(409, "needs_local_file", "视频尚未上传完成，或需要重新选择本机文件")
            path = self.store.path(file.storage_key)
            if not path.is_file():
                raise DomainError(409, "media_missing", "媒体文件缺失，请检查存储后重试")
            return path, file.mime, item.filename
