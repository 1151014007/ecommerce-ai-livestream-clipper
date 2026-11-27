from sqlalchemy import select
from app.contracts import DomainError


async def validate_guards(session, actor, source, guards):
    if set(guards) - {"transcript_head"}:
        raise DomainError(409, "guard_unsupported", "任务版本检查类型未配置")
    if "transcript_head" in guards:
        from app.features.transcripts.models import TranscriptHead

        row = await session.scalar(
            select(TranscriptHead)
            .where(TranscriptHead.source_id == source.id, TranscriptHead.owner_id == actor.user_id)
            .with_for_update()
        )
        actual = str(row.revision_id) if row else None
        if actual != guards["transcript_head"]:
            raise DomainError(409, "transcript_changed", "转写已被修订，请重新检查任务")
