from sqlalchemy import select, func, cast, true
from uuid import UUID
from sqlalchemy.dialects.postgresql import JSONB

from app.contracts import DomainError
from app.features.sources.models import AudioChunk, SourceRevision
from app.features.sources.service import SourceService
from app.features.transcripts.models import TranscriptHead, TranscriptRevision
from app.jobs.models import Job, JobStep, Quote
from app.jobs.service import Command, JobService, digest


def public_revision(row):
    return {
        "id": str(row.id),
        "source_id": str(row.source_id),
        "source_revision_id": str(row.source_revision_id),
        "number": row.number,
        "origin": row.origin,
        "parent_id": str(row.parent_id) if row.parent_id else None,
        "segments": row.segments,
        "created_at": row.created_at.isoformat(),
    }


class TranscriptService(SourceService):
    async def checkpoint(self, actor, source_id, chunk):
        fingerprint = digest({"audio": chunk.sha256, "model": self.cfg.asr_model})
        async with self.db.session() as session:
            rows = list(
                await session.scalars(
                    select(JobStep)
                    .join(Job, Job.id == JobStep.job_id)
                    .join(Quote, Quote.id == Job.quote_id)
                    .where(
                        Job.owner_id == actor.user_id,
                        Job.source_id == source_id,
                        JobStep.input_hash == fingerprint,
                        Quote.config_hash == JobService(self.db, self.cfg).config_hash(),
                    )
                    .order_by(Job.created_at.desc())
                )
            )
            if any(row.state in {"dispatched", "unknown"} for row in rows):
                raise DomainError(409, "provider_result_unknown", "此音频块有未核对的调用，禁止再次提交")
            row = next((row for row in rows if row.state == "succeeded" and row.response is not None), None)
            return (row.response, str(row.id)) if row else (None, None)

    async def plan(self, actor, source_id):
        async with self.db.session() as session:
            source = await self.owned(session, actor, source_id)
            revision = await session.get(SourceRevision, source.revision_id) if source.revision_id else None
            if not revision or not revision.manifest.get("audio_chunks"):
                raise DomainError(409, "audio_not_ready", "请先准备并校验完整音频")
            chunks = list(
                await session.scalars(
                    select(AudioChunk)
                    .where(AudioChunk.source_id == source_id, AudioChunk.owner_id == actor.user_id)
                    .order_by(AudioChunk.sequence)
                )
            )
            head = await session.get(TranscriptHead, source_id)
            expected = str(head.revision_id) if head else None
            revision_id = revision.id
        calls = 0
        for chunk in chunks:
            response, _ = await self.checkpoint(actor, source_id, chunk)
            calls += response is None
        return await JobService(self.db, self.cfg).quote(
            actor,
            Command(
                "transcribe",
                source_id,
                revision_id,
                {"chunk_ids": [str(c.id) for c in chunks], "expected_revision_id": expected},
                calls,
                guards={"transcript_head": expected},
            ),
        )

    async def get(self, actor, source_id, revision_id=None):
        async with self.db.session() as session:
            await self.owned(session, actor, source_id)
            if revision_id is None:
                head = await session.get(TranscriptHead, source_id)
                revision_id = head.revision_id if head else None
            row = await session.get(TranscriptRevision, revision_id) if revision_id else None
            if row is None or row.source_id != source_id or row.owner_id != actor.user_id:
                raise DomainError(404, "transcript_not_found", "此录像尚无转写")
            return public_revision(row)

    async def save(self, actor, source_id, expected, segments, origin, source_revision_id=None, lease=None):
        async with self.db.session() as session:
            job = None
            if lease is not None:
                job = await JobService(self.db, self.cfg).check_lease(session, lease)
                if job.owner_id != actor.user_id or job.source_id != source_id:
                    raise DomainError(409, "lease_lost", "任务与输出对象不匹配")
                if job.cancel_requested:
                    raise DomainError(409, "cancelled", "任务已取消，不发布此结果")
                saved = job.result.get("transcript_revision_id")
                if saved:
                    previous = await session.get(TranscriptRevision, UUID(saved))
                    if (
                        previous is None
                        or previous.owner_id != actor.user_id
                        or previous.source_id != source_id
                    ):
                        raise DomainError(409, "checkpoint_missing", "已发布阶段的结果引用失效")
                    return {**public_revision(previous), "published_current": job.result.get("published_current", True)}
            source = await self.owned(session, actor, source_id, lock=True)
            head = await session.get(TranscriptHead, source_id)
            head_changed = (str(head.revision_id) if head else None) != (str(expected) if expected else None)
            historical = head_changed and job is not None and origin == "asr"
            if head_changed and not historical:
                raise DomainError(409, "transcript_changed", "转写已被修改，请刷新后合并")
            if len({s["id"] for s in segments}) != len(segments) or any(
                not 0 <= s["start_ms"] < s["end_ms"] <= (source.duration_ms or 0) for s in segments
            ):
                raise DomainError(422, "transcript_range", "转写ID重复或时间超出源视频")
            if source.revision_id is None:
                source.revision += 1
                revision = SourceRevision(
                    source_id=source_id,
                    owner_id=actor.user_id,
                    number=source.revision,
                    manifest={
                        "source_sha256": source.sha256,
                        "duration_ms": source.duration_ms,
                        "verification": "client_reported",
                    },
                    input_hash=digest({"sha256": source.sha256, "duration": source.duration_ms}),
                )
                session.add(revision)
                await session.flush()
                source.revision_id = revision.id
            pinned = source_revision_id or source.revision_id
            ref = await session.get(SourceRevision, pinned)
            if ref is None or ref.source_id != source_id or ref.owner_id != actor.user_id:
                raise DomainError(404, "source_not_found", "原始媒体版本不存在")
            row = TranscriptRevision(
                source_id=source_id,
                owner_id=actor.user_id,
                source_revision_id=pinned,
                number=(await session.scalar(select(func.max(TranscriptRevision.number)).where(TranscriptRevision.source_id == source_id)) or 0) + 1,
                parent_id=(UUID(str(expected)) if expected else None) if historical else (head.revision_id if head else None),
                origin=origin,
                segments=segments,
            )
            session.add(row)
            await session.flush()
            if head and not historical:
                head.revision_id, head.number = row.id, row.number
            elif not head:
                session.add(
                    TranscriptHead(
                        source_id=source_id, owner_id=actor.user_id, revision_id=row.id, number=row.number
                    )
                )
            if job is not None:
                job.result = {
                    **job.result,
                    "transcript_revision_id": str(row.id),
                    "segments": len(row.segments),
                    "published_current": not historical,
                }
            return {**public_revision(row), "published_current": not historical}

    async def manual(self, actor, source_id, body):
        from copy import deepcopy

        previous = (
            await self.get(actor, source_id, body.expected_revision_id) if body.expected_revision_id else None
        )
        existing = {s["id"]: s for s in previous["segments"]} if previous else {}
        segments = []
        for segment in body.segments:
            value = segment.model_dump()
            old = existing.get(segment.id)
            if old and all(old[k] == value[k] for k in ["start_ms", "end_ms", "text"]):
                segments.append(deepcopy(old))
            else:
                segments.append(
                    {
                        **value,
                        "timing_source": "manual",
                        "words": [],
                        "provenance": {
                            "edited_by": str(actor.user_id),
                            "previous_revision_id": str(body.expected_revision_id)
                            if body.expected_revision_id
                            else None,
                            "previous_segment_id": segment.id if old else None,
                        },
                    }
                )
        return await self.save(actor, source_id, body.expected_revision_id, segments, "manual")

    async def search(self, actor, source_id, q):
        current = await self.get(actor, source_id)
        from uuid import UUID

        async with self.db.session() as session:
            elements = (
                func.jsonb_array_elements(TranscriptRevision.segments)
                .table_valued("value", with_ordinality="ordinality")
                .lateral()
            )
            value = cast(elements.c.value, JSONB)
            rows = await session.scalars(
                select(value)
                .select_from(TranscriptRevision)
                .join(elements, true())
                .where(
                    TranscriptRevision.id == UUID(current["id"]),
                    TranscriptRevision.owner_id == actor.user_id,
                    value["text"].astext.icontains(q, autoescape=True),
                )
                .order_by(elements.c.ordinality)
            )
            return {"revision_id": current["id"], "items": list(rows)}
