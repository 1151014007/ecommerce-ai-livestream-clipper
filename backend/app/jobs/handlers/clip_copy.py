from uuid import UUID
from app.contracts import Actor, DomainError
from app.features.clips.copy import CopyService, review_copy
from app.features.sources.service import SourceService
from app.jobs.guards import validate_guards
from app.jobs.models import JobStep
from sqlalchemy import select
from app.providers.aliyun.client import AliyunClient
from app.providers.aliyun.text import TextAnalyzer


class CopyHandler:
    def __init__(self, db, cfg, analyzer=None):
        self.db, self.cfg, self.analyzer = db, cfg, analyzer

    async def __call__(self, context, command):
        service = CopyService(self.db, self.cfg)
        payload = command["payload"]
        async with self.db.session() as session:
            job = await context.service.check_lease(session, context.lease)
            actor = Actor(job.owner_id)
            if job.cancel_requested:
                raise DomainError(409, "cancelled", "任务已取消")
            if job.result.get("output_id"):
                return job.result
            source = await SourceService(self.db, self.cfg).owned(session, actor, job.source_id)
            own = await session.scalar(
                select(JobStep).where(JobStep.job_id == job.id, JobStep.step_key == "clip-copy:0")
            )
            raw = (
                own.response
                if own and own.state == "succeeded" and own.input_hash == payload["prompt_hash"]
                else None
            )
        if raw is None:
            raw = await service.checkpoint(actor, UUID(command["source_id"]), payload)
        if raw is None:
            # Fresh paid submissions require current guards; saved responses can
            # still become historical candidates after a manual edit.
            async with self.db.session() as session:
                current = await context.service.check_lease(session, context.lease)
                if current.cancel_requested:
                    raise DomainError(409, "cancelled", "任务已取消")
                source = await SourceService(self.db, self.cfg).owned(session, actor, current.source_id)
                if str(source.revision_id) != command["source_revision_id"]:
                    raise DomainError(409, "source_changed", "原始内容已变更")
                await validate_guards(session, actor, source, command.get("guards", {}))

            async def send(key):
                if self.analyzer:
                    return await self.analyzer.analyze(payload["messages"], key)
                async with AliyunClient(self.cfg) as client:
                    return await TextAnalyzer(client).analyze(payload["messages"], key)

            raw = await context.external("clip-copy:0", payload["prompt_hash"], send)
        reviewed = review_copy(TextAnalyzer.document(raw), payload["evidence"])
        return await service.publish(actor, context, command, reviewed)
