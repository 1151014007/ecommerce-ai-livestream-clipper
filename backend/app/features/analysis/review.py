from typing import Literal
from datetime import datetime, timezone
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from app.contracts import DomainError
from app.features.analysis.models import AnalysisRun, AnalysisBatch
from app.features.analysis.schemas import Candidate
from app.features.analysis.grounding import ground
from app.features.analysis.deduplicate import deduplicate
from app.features.analysis.service import AnalysisService, public_run
from app.features.products.service import product_snapshot
from app.features.transcripts.models import TranscriptHead, TranscriptRevision
from app.jobs.models import Job, JobStep
from app.jobs.service import JobService
from app.providers.aliyun.text import TextAnalyzer
from app.providers.aliyun.client import ProviderError


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal_id: str = Field(pattern=r"^[0-9]{1,3}:[0-9]$")
    expected_revision: int = Field(ge=0)
    decision: Literal["accept", "reject"]
    title: str | None = Field(default=None, min_length=2, max_length=60)
    product_id: str | None = None
    reason: str = Field(default="", max_length=200)


class ReviewService(AnalysisService):
    async def proposals(self, actor, run_id):
        async with self.db.session() as session:
            run = await session.get(AnalysisRun, run_id)
            if run is None or run.owner_id != actor.user_id:
                raise DomainError(404, "analysis_not_found", "分析不存在")
            job = await session.get(Job, run.job_id)
            source = await self.owned(session, actor, run.source_id)
            transcript = await session.get(TranscriptRevision, run.transcript_revision_id)
            batches = list(await session.scalars(select(AnalysisBatch).where(AnalysisBatch.run_id == run.id)))
            references = [batch.checkpoint_step_id for batch in batches if batch.checkpoint_step_id]
            steps = list(await session.scalars(select(JobStep).join(Job, Job.id == JobStep.job_id).where(
                (JobStep.job_id == job.id) | JobStep.id.in_(references), JobStep.state == "succeeded",
                Job.owner_id == actor.user_id, Job.source_id == run.source_id, Job.kind == "analyze")))
            by_id = {step.id: step for step in steps}
            consumed = []
            for batch in batches:
                step = by_id.get(batch.checkpoint_step_id) if batch.checkpoint_step_id else next(
                    (step for step in steps if step.job_id == job.id and step.step_key == f"analysis:{batch.sequence}"), None)
                if step:
                    consumed.append((batch.sequence, step))
            reviews = job.result.get("candidate_reviews", {})
            result = []
            for seq, step in consumed:
                try:
                    values = TextAnalyzer.document(step.response).get("candidates", [])
                except ProviderError:
                    continue
                for index, value in enumerate(values[:10]):
                    try:
                        item = Candidate.model_validate(
                            {k: v for k, v in value.items() if k in Candidate.model_fields}
                        ).model_dump()
                    except (ValidationError, AttributeError):
                        continue
                    proposal_id = f"{seq}:{index}"
                    record = reviews.get(proposal_id, {})
                    error, original_id = None, None
                    try:
                        verified = ground(
                            item,
                            transcript.segments,
                            run.products_snapshot,
                            set(job.command["payload"]["batches"][seq]["owned_ids"]),
                            source.duration_ms,
                        )
                        original_id = verified["id"]
                    except DomainError as failure:
                        error = failure.code
                    result.append(
                        {
                            "proposal_id": proposal_id,
                            **item,
                            "validation_error": error,
                            "original_id": original_id,
                            "revision": record.get("revision", 0),
                            "decision": record.get("decision"),
                            "review_reason": record.get("reason", ""),
                            "reviewed_title": record.get("candidate", {}).get("title")
                            if record.get("candidate")
                            else None,
                        }
                    )
            return {"items": result, "generation_state": job.state}

    async def decide(self, actor, run_id, body):
        available = await self.proposals(actor, run_id)
        proposal = next((p for p in available["items"] if p["proposal_id"] == body.proposal_id), None)
        if proposal is None:
            raise DomainError(404, "proposal_not_found", "可复核的建议不存在")
        async with self.db.session() as session:
            run = await session.get(AnalysisRun, run_id)
            job = await session.scalar(
                select(Job).where(Job.id == run.job_id, Job.owner_id == actor.user_id).with_for_update()
            )
            if job is None:
                raise DomainError(404, "analysis_not_found", "分析不存在")
            source = await self.owned(session, actor, run.source_id, lock=True)
            if run.state not in {"succeeded", "failed", "partial_failed", "reviewed", "cancelled"}:
                raise DomainError(409, "analysis_running", "请在当前分析停止后复核")
            head = await session.get(TranscriptHead, source.id)
            if head is None or head.revision_id != run.transcript_revision_id:
                raise DomainError(409, "transcript_changed", "转写已变更，不能对旧证据直接确认")
            transcript = await session.get(TranscriptRevision, head.revision_id)
            reviews = dict(job.result.get("candidate_reviews", {}))
            old = reviews.get(body.proposal_id, {})
            if old.get("revision", 0) != body.expected_revision:
                raise DomainError(409, "review_changed", "复核决定已更新，请刷新")
            candidate = None
            if body.decision == "accept":
                value = {k: proposal[k] for k in Candidate.model_fields}
                value["title"] = body.title or value["title"]
                value["product_id"] = body.product_id
                products = await product_snapshot(session, actor, source.id, head.revision_id)
                seq = int(body.proposal_id.split(":")[0])
                candidate = ground(
                    value,
                    transcript.segments,
                    products,
                    set(job.command["payload"]["batches"][seq]["owned_ids"]),
                    source.duration_ms,
                )
                candidate.update(
                    origin="operator_review",
                    proposal_id=body.proposal_id,
                    review_revision=body.expected_revision + 1,
                )
            reviews[body.proposal_id] = {
                "revision": body.expected_revision + 1,
                "decision": body.decision,
                "reason": body.reason,
                "original_id": proposal["original_id"],
                "candidate": candidate,
                "reviewer_id": str(actor.user_id),
                "reviewed_at": datetime.now(timezone.utc).isoformat(),
            }
            removed = {r["original_id"] for r in reviews.values() if r.get("original_id")}
            auto = [
                c for c in run.candidates if c.get("origin") != "operator_review" and c["id"] not in removed
            ]
            manual = [
                r["candidate"] for r in reviews.values() if r.get("candidate") and r["decision"] == "accept"
            ]
            run.candidates = deduplicate(manual + auto)
            run.state = "reviewed"
            job.result = {**job.result, "candidate_reviews": reviews}
            JobService.event(
                session,
                job,
                "candidate_reviewed",
                {"proposal_id": body.proposal_id, "decision": body.decision},
            )
            return public_run(run)
