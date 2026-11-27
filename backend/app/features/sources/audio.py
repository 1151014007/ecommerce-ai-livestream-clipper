import asyncio
import hashlib
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.contracts import Actor, DomainError
from app.dependencies.auth import get_actor
from app.features.sources.models import AudioChunk, SourceRevision
from app.features.sources.service import SourceService, public_source
from app.jobs.service import digest
from app.media.probe import decode_audio_duration, probe

router = APIRouter(prefix="/api/v1", tags=["audio import"])
Owner = Annotated[Actor, Depends(get_actor)]


def public_chunk(row):
    return {
        "id": str(row.id),
        "sequence": row.sequence,
        "start_ms": row.media_start_ms,
        "end_ms": row.media_end_ms,
        "sha256": row.sha256,
        "size_bytes": row.size_bytes,
        "metadata": row.info,
    }


class AudioComplete(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=0)
    last_sequence: int = Field(ge=0, le=399)


class AudioService(SourceService):
    async def list_chunks(self, actor, source_id):
        async with self.db.session() as session:
            await self.owned(session, actor, source_id)
            rows = await session.scalars(
                select(AudioChunk)
                .where(AudioChunk.source_id == source_id, AudioChunk.owner_id == actor.user_id)
                .order_by(AudioChunk.sequence)
            )
            return {"items": [public_chunk(row) for row in rows]}

    async def put_chunk(self, actor, source_id, sequence, start, end, sha, format, request):
        async with self.db.session() as session:
            source = await self.owned(session, actor, source_id, lock=True)
            if (
                end <= start
                or not source.duration_ms
                or end > source.duration_ms
                or end - start > self.cfg.asr_chunk_target_seconds * 1000
            ):
                raise DomainError(422, "audio_range", "音频块区间超出当前视频或分块上限")
            chunks, size = [], 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > 8 * 1024**2:
                    raise DomainError(413, "audio_chunk_large", "单个音频块上限为 8 MiB")
                chunks.append(chunk)
            data = b"".join(chunks)
            if not data:
                raise DomainError(422, "audio_empty", "音频块不能为空")
            if hashlib.sha256(data).hexdigest() != sha:
                raise DomainError(409, "audio_hash", "音频指纹校验失败")
            old = await session.scalar(
                select(AudioChunk).where(AudioChunk.source_id == source_id, AudioChunk.sequence == sequence)
            )
            if old:
                if (old.sha256, old.media_start_ms, old.media_end_ms) != (sha, start, end):
                    raise DomainError(409, "audio_conflict", "音频块已存在且内容不同")
                return public_chunk(old)
            current = await session.get(SourceRevision, source.revision_id) if source.revision_id else None
            if current and current.manifest.get("audio_chunks"):
                raise DomainError(409, "audio_sealed", "此版本音频清单已封存")
            total = await session.scalar(
                select(func.coalesce(func.sum(AudioChunk.size_bytes), 0)).where(
                    AudioChunk.source_id == source_id
                )
            )
            if total + size > 256 * 1024**2:
                raise DomainError(413, "audio_total_limit", "单个视频的音频上传总量上限为 256 MiB")
            key = f"audio/{actor.user_id}/{source_id}/{uuid4().hex}.{format}"
            path = self.store.path(key)
            await asyncio.to_thread(self.store.write, key, data)
            try:
                info = await probe(path, self.cfg, extension=format, audio_only=True)
                if info["channels"] != 1 or info["sample_rate"] not in (
                    {48000} if format == "opus" else {16000}
                ):
                    raise DomainError(422, "audio_spec", "请上传 16 kHz 单声道 MP3/WAV 音频块")
                decoded = await decode_audio_duration(path, self.cfg, format)
                if abs(decoded - (end - start)) > 100:
                    raise DomainError(422, "audio_duration", "实际解码时长与声明的音频区间不一致")
                info = {
                    **info,
                    "decoded_duration_ms": decoded,
                    "format": format,
                    "verification": "server_decoded",
                }
                row = AudioChunk(
                    owner_id=actor.user_id,
                    source_id=source_id,
                    sequence=sequence,
                    media_start_ms=start,
                    media_end_ms=end,
                    sha256=sha,
                    storage_key=key,
                    size_bytes=size,
                    info=info,
                )
                session.add(row)
                await session.flush()
                return public_chunk(row)
            except BaseException:
                path.unlink(missing_ok=True)
                raise

    async def seal(self, actor, source_id, body):
        async with self.db.session() as session:
            source = await self.owned(session, actor, source_id, lock=True)
            current = await session.get(SourceRevision, source.revision_id) if source.revision_id else None
            if current and current.manifest.get("audio_chunks"):
                if len(current.manifest["audio_chunks"]) != body.last_sequence + 1:
                    raise DomainError(409, "audio_changed", "已封存的音频清单不同")
                return public_source(source)
            if source.revision != body.expected_revision:
                raise DomainError(409, "source_changed", "直播版本已变更")
            rows = list(
                await session.scalars(
                    select(AudioChunk)
                    .where(AudioChunk.source_id == source_id, AudioChunk.owner_id == actor.user_id)
                    .order_by(AudioChunk.sequence)
                )
            )
            if [r.sequence for r in rows] != list(range(body.last_sequence + 1)):
                raise DomainError(409, "audio_missing", "音频分块不完整，请继续上传缺失部分")
            expected_start = 0
            target = self.cfg.asr_chunk_target_seconds * 1000
            for index, row in enumerate(rows):
                if row.info.get("verification") != "server_decoded" or "decoded_duration_ms" not in row.info:
                    path = self.store.path(row.storage_key)
                    if not path.is_file() or path.stat().st_size > 8 * 1024**2:
                        raise DomainError(409, "audio_missing", "已有音频块缺失或超过限制")
                    data = await asyncio.to_thread(path.read_bytes)
                    if hashlib.sha256(data).hexdigest() != row.sha256:
                        raise DomainError(409, "audio_hash", "已有音频块指纹不一致")
                    extension = path.suffix[1:]
                    info = await probe(path, self.cfg, extension=extension, audio_only=True)
                    decoded = await decode_audio_duration(path, self.cfg, extension)
                    if abs(decoded - (row.media_end_ms - row.media_start_ms)) > 100:
                        raise DomainError(422, "audio_duration", "已有音频实际时长与区间不一致")
                    row.info = {
                        **info,
                        "decoded_duration_ms": decoded,
                        "format": extension,
                        "verification": "server_decoded",
                    }
                if row.media_start_ms != expected_start or (
                    index < len(rows) - 1 and row.media_end_ms - row.media_start_ms != target
                ):
                    raise DomainError(422, "audio_coverage", "音频清单存在缺口或重叠范围不正确")
                expected_start = row.media_end_ms - self.cfg.asr_overlap_ms
            if rows[-1].media_end_ms != source.duration_ms:
                raise DomainError(422, "audio_coverage", "音频没有覆盖完整视频时长")
            manifest = {
                "source_sha256": source.sha256,
                "duration_ms": source.duration_ms,
                "audio_chunks": [
                    {
                        "id": str(r.id),
                        "sequence": r.sequence,
                        "sha256": r.sha256,
                        "start_ms": r.media_start_ms,
                        "end_ms": r.media_end_ms,
                    }
                    for r in rows
                ],
            }
            source.revision += 1
            revision = SourceRevision(
                owner_id=actor.user_id,
                source_id=source_id,
                number=source.revision,
                manifest=manifest,
                input_hash=digest(manifest),
            )
            session.add(revision)
            await session.flush()
            source.revision_id = revision.id
            source.media_info = {
                **source.media_info,
                "audio_verified": True,
                "audio_chunks": len(rows),
                "audio_bytes": sum(r.size_bytes for r in rows),
            }
            return public_source(source)


def service(request):
    return AudioService(request.app.state.db, request.app.state.settings)


@router.get("/source-limits")
async def limits(request: Request, actor: Owner):
    cfg = request.app.state.settings
    return {
        "audio_chunk_target_ms": cfg.asr_chunk_target_seconds * 1000,
        "overlap_ms": cfg.asr_overlap_ms,
        "audio_chunk_max_bytes": 8 * 1024**2,
        "audio_total_max_bytes": 256 * 1024**2,
        "local_max_bytes": 8 * 1024**3,
        "local_max_duration_ms": 6 * 3600 * 1000,
        "format": "mp3",
    }


@router.get("/sources/{source_id}/audio-chunks")
async def chunks(source_id: UUID, request: Request, actor: Owner):
    return await service(request).list_chunks(actor, source_id)


@router.put("/sources/{source_id}/audio-chunks/{sequence}")
async def put(
    source_id: UUID,
    sequence: int,
    request: Request,
    actor: Owner,
    start_ms: int = Query(ge=0),
    end_ms: int = Query(gt=0),
    sha256: str = Query(pattern=r"^[a-f0-9]{64}$"),
    format: Literal["mp3", "wav", "opus"] = "mp3",
):
    if not 0 <= sequence < 400:
        raise DomainError(422, "audio_sequence", "音频块序号超出范围")
    return await service(request).put_chunk(
        actor, source_id, sequence, start_ms, end_ms, sha256, format, request
    )


@router.post("/sources/{source_id}/audio-complete")
async def complete(source_id: UUID, body: AudioComplete, request: Request, actor: Owner):
    return await service(request).seal(actor, source_id, body)
