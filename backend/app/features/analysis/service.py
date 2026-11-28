from uuid import UUID
from sqlalchemy import select
from app.contracts import DomainError
from app.features.analysis.batching import make_batches
from app.features.analysis.deduplicate import deduplicate
from app.features.analysis.models import AnalysisRun, AnalysisBatch
from app.features.products.service import product_snapshot
from app.features.sources.service import SourceService
from app.features.transcripts.models import TranscriptHead
from app.features.transcripts.service import TranscriptService
from app.jobs.guards import validate_guards
from app.jobs.models import Job, JobStep, Quote
from app.jobs.service import Command, JobService, digest


def public_run(row):
    return {
        "id": str(row.id),
        "job_id": str(row.job_id),
        "source_id": str(row.source_id),
        "transcript_revision_id": str(row.transcript_revision_id),
        "state": row.state,
        "candidates": row.candidates,
        "total_batches": row.total_batches,
        "completed_batches": row.completed_batches,
        "failed_batches": row.failed_batches,
        "products_snapshot": row.products_snapshot,
        "created_at": row.created_at.isoformat(),
    }


class AnalysisService(SourceService):
    def batch_hash(self, batch):
        return digest({"prompt": batch["prompt_hash"], "model": self.cfg.answer_model})

    async def checkpoint(self, actor, source_id, batch, *, with_reference=False):
        async with self.db.session() as session:
            rows = list(
                await session.scalars(
                    select(JobStep)
                    .join(Job, JobStep.job_id == Job.id)
                    .join(Quote, Quote.id == Job.quote_id)
                    .where(
                        Job.owner_id == actor.user_id,
                        Job.source_id == source_id,
                        Job.kind == "analyze",
                        JobStep.input_hash == self.batch_hash(batch),
                        Quote.config_hash == JobService(self.db, self.cfg).config_hash(),
                    )
                    .order_by(Job.created_at.desc())
                )
            )
            if any(row.state in {"dispatched", "unknown"} for row in rows):
                raise DomainError(409, "provider_result_unknown", "此批次存在未确认请求，禁止再次提交")
            row = next((r for r in rows if r.state == "succeeded" and r.response is not None), None)
            return (row.response if row else None, row.id if row else None) if with_reference else (row.response if row else None)

    async def plan(self, actor, source_id):
        transcript = await TranscriptService(self.db, self.cfg).get(actor, source_id)
        async with self.db.session() as session:
            source = await self.owned(session, actor, source_id)
            products = await product_snapshot(session, actor, source_id, UUID(transcript["id"]))
            revision_id = source.revision_id
        batches = make_batches(transcript["segments"], products)
        requests = 0
        for batch in batches:
            requests += (await self.checkpoint(actor, source_id, batch)) is None
        product_hash = digest(products)
        return await JobService(self.db, self.cfg).quote(
            actor,
            Command(
                "analyze",
                source_id,
                revision_id,
                {
                    "transcript_revision_id": transcript["id"],
                    "products_snapshot": products,
                    "products_hash": product_hash,
                    "batches": batches,
                },
                requests,
                guards={"transcript_head": transcript["id"], "products_hash": product_hash},
            ),
        )

    async def ensure_run(self, actor, lease, command):
        async with self.db.session() as session:
            job = await JobService(self.db, self.cfg).check_lease(session, lease)
            if job.cancel_requested:
                raise DomainError(409, "cancelled", "任务已取消")
            source = await self.owned(session, actor, job.source_id, lock=True)
            await validate_guards(session, actor, source, command.get("guards", {}))
            run = await session.scalar(select(AnalysisRun).where(AnalysisRun.job_id == job.id))
            if run is None:
                run = AnalysisRun(
                    job_id=job.id,
                    source_id=source.id,
                    owner_id=actor.user_id,
                    transcript_revision_id=UUID(command["payload"]["transcript_revision_id"]),
                    products_hash=command["payload"]["products_hash"],
                    products_snapshot=command["payload"]["products_snapshot"],
                    total_batches=len(command["payload"]["batches"]),
                )
                session.add(run)
                await session.flush()
                for batch in command["payload"]["batches"]:
                    session.add(
                        AnalysisBatch(
                            run_id=run.id, sequence=batch["sequence"], input_hash=self.batch_hash(batch)
                        )
                    )
                job.result = {
                    **job.result,
                    "analysis_run_id": str(run.id),
                    "completed_batches": 0,
                    "failed_batches": 0,
                }
            return public_run(run)

    async def record_checkpoint(self, actor, lease, run_id, sequence, step_id):
        async with self.db.session() as session:
            job = await JobService(self.db, self.cfg).check_lease(session, lease)
            run = await session.get(AnalysisRun, run_id)
            step_job = await session.scalar(select(Job).join(JobStep, JobStep.job_id == Job.id).where(
                JobStep.id == step_id, JobStep.state == "succeeded", Job.owner_id == actor.user_id,
                Job.source_id == job.source_id, Job.kind == "analyze"))
            if not run or run.job_id != job.id or not step_job:
                raise DomainError(409, "checkpoint_missing", "分析响应引用不存在")
            batch = await session.scalar(select(AnalysisBatch).where(AnalysisBatch.run_id == run_id, AnalysisBatch.sequence == sequence).with_for_update())
            batch.checkpoint_step_id = step_id

    async def apply(self, actor, lease, command, run_id, sequence, candidates, error_code=None):
        async with self.db.session() as session:
            job = await JobService(self.db, self.cfg).check_lease(session, lease)
            if job.cancel_requested:
                raise DomainError(409, "cancelled", "任务已取消")
            source = await self.owned(session, actor, job.source_id, lock=True)
            await validate_guards(session, actor, source, command.get("guards", {}))
            run = await session.get(AnalysisRun, run_id)
            if run is None or run.job_id != job.id or run.owner_id != actor.user_id:
                raise DomainError(404, "analysis_not_found", "分析批次不存在")
            batch = await session.scalar(
                select(AnalysisBatch).where(
                    AnalysisBatch.run_id == run.id, AnalysisBatch.sequence == sequence
                )
            )
            if batch.state in {"succeeded", "failed", "partial_failed"}:
                return public_run(run)
            batch.state, batch.candidates, batch.error_code = (
                ("partial_failed" if error_code and candidates else "failed" if error_code else "succeeded"),
                candidates,
                error_code,
            )
            await session.flush()
            batches = list(await session.scalars(select(AnalysisBatch).where(AnalysisBatch.run_id == run.id)))
            run.completed_batches = sum(b.state in {"succeeded", "partial_failed"} for b in batches)
            run.failed_batches = sum(b.state in {"failed", "partial_failed"} for b in batches)
            run.candidates = deduplicate(
                [c for b in batches if b.state in {"succeeded", "partial_failed"} for c in b.candidates]
            )
            if all(b.state in {"succeeded", "failed", "partial_failed"} for b in batches):
                run.state = (
                    "partial_failed"
                    if run.failed_batches and run.completed_batches
                    else "failed"
                    if run.failed_batches
                    else "succeeded"
                )
            job.result = {
                **job.result,
                "analysis_run_id": str(run.id),
                "completed_batches": run.completed_batches,
                "failed_batches": run.failed_batches,
                "candidates": len(run.candidates),
            }
            JobService.event(
                session, job, "analysis_batch_completed", {"sequence": sequence, "batch_state": batch.state}
            )
            return public_run(run)

    async def finish_empty(self, actor, lease, run_id):
        async with self.db.session() as session:
            job = await JobService(self.db, self.cfg).check_lease(session, lease)
            run = await session.get(AnalysisRun, run_id)
            if run.owner_id != actor.user_id or run.job_id != job.id:
                raise DomainError(404, "analysis_not_found", "分析不存在")
            run.state = "succeeded"

    async def get(self, actor, run_id):
        async with self.db.session() as session:
            run = await session.get(AnalysisRun, run_id)
            if run is None or run.owner_id != actor.user_id:
                raise DomainError(404, "analysis_not_found", "分析记录不存在")
            item = public_run(run)
            job = await session.get(Job, run.job_id)
            item["generation_state"] = job.state
            item["billing_needs_check"] = job.error_code == "provider_result_unknown"
            head = await session.get(TranscriptHead, run.source_id)
            item["transcript_changed"] = not head or head.revision_id != run.transcript_revision_id
            current = await product_snapshot(
                session, actor, run.source_id, head.revision_id if head else None
            )
            item["products_changed"] = digest(current) != run.products_hash
            return item

    async def list(self, actor, source_id):
        async with self.db.session() as session:
            await self.owned(session, actor, source_id)
            rows = await session.scalars(
                select(AnalysisRun)
                .where(AnalysisRun.source_id == source_id, AnalysisRun.owner_id == actor.user_id)
                .order_by(AnalysisRun.created_at.desc())
                .limit(50)
            )
            return {"items": [public_run(row) for row in rows]}
