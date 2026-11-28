from uuid import UUID
from pydantic import ValidationError
from app.contracts import Actor, DomainError
from app.features.analysis.grounding import ground
from app.features.analysis.schemas import Proposal
from app.features.analysis.service import AnalysisService
from app.features.transcripts.service import TranscriptService
from app.jobs.models import Job, JobStep
from sqlalchemy import select
from app.jobs.worker import TaskResult
from app.providers.aliyun.client import AliyunClient, ProviderError
from app.providers.aliyun.text import TextAnalyzer


class AnalysisHandler:
    def __init__(self, db, cfg, analyzer=None):
        self.db, self.cfg, self.analyzer = db, cfg, analyzer

    async def __call__(self, ctx, command):
        async with self.db.session() as session:
            job = await session.get(Job, ctx.lease.job_id)
            actor = Actor(job.owner_id)
            source_id = job.source_id
        service = AnalysisService(self.db, self.cfg)
        run = await service.ensure_run(actor, ctx.lease, command)
        transcript = await TranscriptService(self.db, self.cfg).get(
            actor, source_id, UUID(command["payload"]["transcript_revision_id"])
        )
        from app.features.sources.models import Source

        async with self.db.session() as session:
            duration = (await session.get(Source, source_id)).duration_ms
        for batch in command["payload"]["batches"]:
            if await ctx.service.heartbeat(ctx.lease):
                raise DomainError(409, "cancelled", "任务已取消")
            raw, step_id = await service.checkpoint(actor, source_id, batch, with_reference=True)
            if raw is None:

                async def send(key):
                    if self.analyzer:
                        return await self.analyzer.analyze(batch["messages"], key)
                    async with AliyunClient(self.cfg) as client:
                        return await TextAnalyzer(client).analyze(batch["messages"], key)

                raw = await ctx.external(f"analysis:{batch['sequence']}", service.batch_hash(batch), send)
                async with self.db.session() as session:
                    step_id = await session.scalar(select(JobStep.id).where(JobStep.job_id == ctx.lease.job_id, JobStep.step_key == f"analysis:{batch['sequence']}"))
            await service.record_checkpoint(actor, ctx.lease, UUID(run["id"]), batch["sequence"], step_id)
            try:
                output = Proposal.model_validate(TextAnalyzer.document(raw))
                candidates = []
                rejected = []
                for candidate in output.candidates:
                    try:
                        candidates.append(
                            ground(
                                candidate,
                                transcript["segments"],
                                command["payload"]["products_snapshot"],
                                set(batch["owned_ids"]),
                                duration,
                            )
                        )
                    except DomainError as error:
                        rejected.append(error.code)
                run = await service.apply(
                    actor,
                    ctx.lease,
                    command,
                    UUID(run["id"]),
                    batch["sequence"],
                    candidates,
                    rejected[0] if rejected else None,
                )
            except (ValidationError, ProviderError) as error:
                run = await service.apply(
                    actor,
                    ctx.lease,
                    command,
                    UUID(run["id"]),
                    batch["sequence"],
                    [],
                    error.code if isinstance(error, ProviderError) else "candidate_schema",
                )
            except DomainError as error:
                if error.code in {"lease_lost", "cancelled", "transcript_changed", "products_changed"}:
                    raise
                run = await service.apply(
                    actor, ctx.lease, command, UUID(run["id"]), batch["sequence"], [], error.code
                )
        if not command["payload"]["batches"]:
            await service.finish_empty(actor, ctx.lease, UUID(run["id"]))
            run["state"] = "succeeded"
        return TaskResult(
            run["state"],
            {
                "analysis_run_id": run["id"],
                "candidates": len(run["candidates"]),
                "completed_batches": run["completed_batches"],
                "failed_batches": run["failed_batches"],
            },
        )
