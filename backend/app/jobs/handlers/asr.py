import hashlib
from uuid import UUID
from sqlalchemy import select

from app.contracts import Actor, DomainError
from app.features.sources.models import AudioChunk, Source
from app.features.sources.store import PrivateStore
from app.features.transcripts.models import TranscriptHead
from app.features.transcripts.models import TranscriptRevision
from app.features.transcripts.service import TranscriptService
from app.features.transcripts.timeline import normalize_batches
from app.jobs.models import Job, JobStep
from app.jobs.service import digest
from app.providers.aliyun.asr import Transcriber, normalize
from app.providers.aliyun.client import AliyunClient, ProviderError


class ASRHandler:
    def __init__(self, db, cfg, transcriber=None):
        self.db, self.cfg, self.transcriber = db, cfg, transcriber

    async def __call__(self, ctx, command):
        async with self.db.session() as session:
            job = await session.get(Job, ctx.lease.job_id)
            actor = Actor(job.owner_id)
            source = await session.get(Source, job.source_id)
            if job.result.get("transcript_revision_id"):
                prior = await session.get(TranscriptRevision, UUID(job.result["transcript_revision_id"]))
                if prior is None or prior.owner_id != actor.user_id or prior.source_id != source.id:
                    raise DomainError(409, "checkpoint_missing", "已发布转写引用失效")
                return {"transcript_revision_id": str(prior.id), "segments": len(prior.segments), "published_current": job.result.get("published_current", True)}
            head = await session.get(TranscriptHead, source.id)
            if (str(head.revision_id) if head else None) != command["payload"]["expected_revision_id"]:
                raise DomainError(409, "transcript_changed", "人工转写已变更，停止此任务")
            source_ref = {
                "id": str(source.id),
                "revision_id": command["source_revision_id"],
                "duration_ms": source.duration_ms,
            }
            chunks = list(
                await session.scalars(
                    select(AudioChunk)
                    .where(
                        AudioChunk.source_id == source.id,
                        AudioChunk.owner_id == actor.user_id,
                        AudioChunk.id.in_([UUID(x) for x in command["payload"]["chunk_ids"]]),
                    )
                    .order_by(AudioChunk.sequence)
                )
            )
            if len(chunks) != len(command["payload"]["chunk_ids"]):
                raise DomainError(404, "audio_missing", "音频块引用不存在")
        service = TranscriptService(self.db, self.cfg)
        batches = []
        for chunk in chunks:
            if await ctx.service.heartbeat(ctx.lease):
                raise DomainError(409, "cancelled", "任务已取消，不再处理后续音频")
            raw, step_id = await service.checkpoint(actor, source.id, chunk)
            if raw is None:
                path = PrivateStore(self.cfg.media_root).path(chunk.storage_key)
                data = path.read_bytes()
                if len(data) > 8 * 1024**2 or hashlib.sha256(data).hexdigest() != chunk.sha256:
                    raise DomainError(409, "audio_changed", "已保存音频的指纹不一致")

                async def call(key):
                    if self.transcriber:
                        return await self.transcriber.transcribe(
                            data, chunk.info.get("format", path.suffix[1:]), key
                        )
                    async with AliyunClient(self.cfg) as client:
                        return await Transcriber(client).transcribe(
                            data, chunk.info.get("format", path.suffix[1:]), key
                        )

                step_key = "asr:" + str(chunk.id)
                raw = await ctx.external(
                    step_key, digest({"audio": chunk.sha256, "model": self.cfg.asr_model}), call
                )
                async with self.db.session() as session:
                    step_id = str(
                        await session.scalar(
                            select(JobStep.id).where(
                                JobStep.job_id == ctx.lease.job_id, JobStep.step_key == step_key
                            )
                        )
                    )
            try:
                result = normalize(
                    raw,
                    chunk.media_end_ms - chunk.media_start_ms,
                    encoded_duration_ms=chunk.info["duration_ms"],
                )
            except ProviderError as error:
                raise DomainError(422, error.code, str(error)) from None
            batches.append(
                {
                    "sequence": chunk.sequence,
                    "start_ms": chunk.media_start_ms,
                    "end_ms": chunk.media_end_ms,
                    "chunk_id": str(chunk.id),
                    "provider_step_id": step_id,
                    "normalized": result,
                }
            )
        segments = normalize_batches(batches, source_ref)
        revision = await service.save(
            actor,
            source.id,
            command["payload"]["expected_revision_id"],
            segments,
            "asr",
            UUID(command["source_revision_id"]),
            lease=ctx.lease,
        )
        return {"transcript_revision_id": revision["id"], "segments": len(segments), "published_current": revision["published_current"]}
