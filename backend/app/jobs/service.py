from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert

from app.contracts import DomainError
from app.features.sources.service import SourceService
from app.jobs.models import BudgetDay, Job, JobEvent, JobStep, Quote, UsageCall

TERMINAL = {"succeeded", "failed", "cancelled", "needs_check", "needs_local_file", "partial_failed"}
KINDS = {"transcribe", "analyze", "render", "copy", "cover", "package", "prepare_audio"}


def digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def credit(value):
    return format(Decimal(value).normalize(), "f")


@dataclass(frozen=True)
class Command:
    kind: str
    source_id: UUID
    source_revision_id: UUID
    payload: dict
    calls: int = 0
    guards: dict | None = None

    def document(self):
        value = {
            "kind": self.kind,
            "source_id": str(self.source_id),
            "source_revision_id": str(self.source_revision_id),
            "payload": self.payload,
            "calls": self.calls,
        }
        if self.guards:
            value["guards"] = self.guards
        return value


@dataclass(frozen=True)
class Lease:
    job_id: UUID
    worker_id: str
    fence: int
    lease_until: datetime


def public_job(row):
    return {
        "id": str(row.id),
        "source_id": str(row.source_id),
        "kind": row.kind,
        "state": row.state,
        "cancel_requested": row.cancel_requested,
        "event_seq": row.event_seq,
        "result": row.result,
        "error_code": row.error_code,
        "created_at": row.created_at.isoformat(),
    }


class JobService:
    def __init__(self, db, cfg):
        self.db, self.cfg = db, cfg

    def config_hash(self):
        return digest(
            {
                "profile": self.cfg.aliyun_api_profile,
                "base": self.cfg.dashscope_base_url,
                "asr": self.cfg.asr_model,
                "text": self.cfg.answer_model,
                "reserve": str(self.cfg.cloud_credit_reserve_per_call),
                "chunk": self.cfg.asr_chunk_target_seconds,
                "overlap": self.cfg.asr_overlap_ms,
            }
        )

    @staticmethod
    def bulk_required(source, calls):
        return bool(calls and (calls > 2 or (source.duration_ms or 0) > 90000))

    def guard_bulk(self, source, calls):
        if self.bulk_required(source, calls) and not self.cfg.cloud_bulk_enabled:
            raise DomainError(409, "cloud_bulk_disabled", "超过90秒或2次请求属于批量云任务，请先开启批量调用")

    async def quote(self, actor, command: Command):
        if command.kind not in KINDS or not 0 <= command.calls <= 400:
            raise DomainError(422, "invalid_command", "任务类型或请求数量不正确")
        async with self.db.session() as session:
            source = await SourceService(self.db, self.cfg).owned(session, actor, command.source_id)
            if source.revision_id != command.source_revision_id:
                raise DomainError(409, "source_changed", "原始内容已变更，请重新检查")
            row = Quote(
                owner_id=actor.user_id,
                command=command.document(),
                input_hash=digest(command.document()),
                config_hash=self.config_hash(),
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
            )
            session.add(row)
            await session.flush()
            return {
                "id": str(row.id),
                "input_hash": row.input_hash,
                "expires_at": row.expires_at.isoformat(),
                "requests": command.calls,
                "bulk_required": self.bulk_required(source, command.calls),
                "bulk_enabled": self.cfg.cloud_bulk_enabled,
                "small_sample_max_requests": 2,
                "small_sample_max_duration_ms": 90000,
                "reserved_credits": credit(command.calls * self.cfg.cloud_credit_reserve_per_call),
                "credit_note": "内部调用预留额度，不代表供应商实际费用或硬性消费封顶",
                "command": row.command,
            }

    @staticmethod
    def event(session, job, name, data=None):
        job.event_seq += 1
        session.add(
            JobEvent(job_id=job.id, seq=job.event_seq, event=name, data={"state": job.state, **(data or {})})
        )

    async def day(self, session, day):
        await session.execute(insert(BudgetDay).values(day=day, held=0, spent=0).on_conflict_do_nothing())
        return await session.scalar(select(BudgetDay).where(BudgetDay.day == day).with_for_update())

    async def submit(self, actor, quote_id, key):
        if not key or len(key) > 160:
            raise DomainError(422, "idempotency_required", "需要有效的幂等键")
        async with self.db.session() as session:
            quote = await session.scalar(
                select(Quote)
                .where(Quote.id == UUID(str(quote_id)), Quote.owner_id == actor.user_id)
                .with_for_update()
            )
            if quote is None:
                raise DomainError(404, "quote_not_found", "任务检查记录不存在")
            now = await session.scalar(select(func.now()))
            day = await self.day(session, now.date())
            existing = await session.scalar(
                select(Job).where(Job.owner_id == actor.user_id, Job.idempotency_key == key)
            )
            if existing:
                if existing.input_hash != quote.input_hash:
                    raise DomainError(409, "idempotency_conflict", "相同幂等键对应的任务参数不同")
                return public_job(existing)
            used = await session.scalar(select(Job.id).where(Job.quote_id == quote.id))
            if used:
                raise DomainError(409, "quote_consumed", "此检查记录已确认，请查看原任务")
            if quote.expires_at <= now or quote.config_hash != self.config_hash():
                raise DomainError(409, "quote_expired", "检查结果已过期或模型配置已变更")
            command = quote.command
            source = await SourceService(self.db, self.cfg).owned(
                session, actor, UUID(command["source_id"]), lock=True
            )
            if str(source.revision_id) != command["source_revision_id"]:
                raise DomainError(409, "source_changed", "原始内容已变更，请重新检查")
            from app.jobs.guards import validate_guards

            await validate_guards(session, actor, source, command.get("guards", {}), db=self.db, cfg=self.cfg)
            calls = command["calls"]
            reserve = self.cfg.cloud_credit_reserve_per_call * calls
            self.guard_bulk(source, calls)
            if calls and not self.cfg.cloud_enabled:
                raise DomainError(409, "cloud_disabled", "云模型调用尚未启用")
            if calls and (
                reserve > self.cfg.cloud_max_reserved_credits_per_run
                or day.held + day.spent + reserve > self.cfg.cloud_daily_limit_credits
            ):
                raise DomainError(409, "budget_exceeded", "本次任务超过内部预留额度，请调整任务或设置")
            day.held += reserve
            row = Job(
                owner_id=actor.user_id,
                source_id=source.id,
                quote_id=quote.id,
                idempotency_key=key,
                input_hash=quote.input_hash,
                command={**command, "reserve_per_call": str(self.cfg.cloud_credit_reserve_per_call)},
                kind=command["kind"],
                reserved_day=now.date(),
                reserved_credits=reserve,
            )
            session.add(row)
            await session.flush()
            self.event(session, row, "queued")
            return public_job(row)

    async def owned(self, session, actor, job_id, lock=False):
        stmt = select(Job).where(Job.id == UUID(str(job_id)), Job.owner_id == actor.user_id)
        if lock:
            stmt = stmt.with_for_update()
        row = await session.scalar(stmt)
        if row is None:
            raise DomainError(404, "job_not_found", "任务不存在")
        return row

    async def get(self, actor, job_id):
        async with self.db.session() as session:
            return public_job(await self.owned(session, actor, job_id))

    async def list(self, actor, source_id=None):
        async with self.db.session() as session:
            stmt = select(Job).where(Job.owner_id == actor.user_id)
            if source_id:
                stmt = stmt.where(Job.source_id == source_id)
            return {
                "items": [
                    public_job(j)
                    for j in await session.scalars(stmt.order_by(Job.created_at.desc()).limit(100))
                ]
            }

    async def check_lease(self, session, lease):
        row = await session.scalar(select(Job).where(Job.id == lease.job_id).with_for_update())
        now = await session.scalar(select(func.now()))
        if (
            row is None
            or row.fence != lease.fence
            or row.worker_id != lease.worker_id
            or row.state != "running"
            or row.lease_until <= now
        ):
            raise DomainError(409, "lease_lost", "任务处理权已失效")
        return row

    async def claim(self, worker_id, job_id=None):
        async with self.db.session() as session:
            # A database-scoped transaction lock protects the global concurrency count;
            # ownership of each job still uses SKIP LOCKED and a fencing generation.
            await session.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:scope))"),
                {"scope": self.db.schema + ":job-claim"},
            )
            now = await session.scalar(select(func.now()))
            expired = list(
                await session.scalars(
                    select(Job)
                    .where(Job.state == "running", Job.lease_until <= now)
                    .limit(10)
                    .with_for_update(skip_locked=True)
                )
            )
            for job in expired:
                unknown = list(
                    await session.scalars(
                        select(JobStep).where(JobStep.job_id == job.id, JobStep.state == "dispatched")
                    )
                )
                if unknown:
                    for step in unknown:
                        step.state = "unknown"
                        call = await session.scalar(select(UsageCall).where(UsageCall.step_id == step.id))
                        call.state = "unknown"
                    await self.mark_unknown_run(session, job, unknown)
                    await self.release_unsent(session, job)
                else:
                    job.state = "queued"
                job.worker_id, job.lease_until = None, None
                self.event(session, job, "lease_expired")
            await session.flush()
            running = list(
                await session.scalars(select(Job).where(Job.state == "running", Job.lease_until > now))
            )
            cloud_running = sum(j.command["calls"] > 0 for j in running)
            local_running = sum(j.command["calls"] == 0 for j in running)
            candidate_query = select(Job).where(Job.state == "queued")
            if job_id is not None:
                candidate_query = candidate_query.where(Job.id == job_id)
            candidates = list(
                await session.scalars(
                    candidate_query.order_by(Job.created_at).limit(50).with_for_update(skip_locked=True)
                )
            )
            for row in candidates:
                if row.cancel_requested:
                    await self.release_unsent(session, row)
                    row.state = "cancelled"
                    self.event(session, row, "cancelled")
                    continue
                if (row.command["calls"] > 0 and cloud_running >= self.cfg.cloud_max_concurrency) or (
                    row.command["calls"] == 0 and local_running >= 1
                ):
                    continue
                row.fence += 1
                row.worker_id, row.state = worker_id, "running"
                row.lease_until = now + timedelta(seconds=self.cfg.job_lease_seconds)
                self.event(session, row, "running")
                return Lease(row.id, worker_id, row.fence, row.lease_until)
            return None

    async def heartbeat(self, lease):
        async with self.db.session() as session:
            row = await self.check_lease(session, lease)
            row.lease_until = (await session.scalar(select(func.now()))) + timedelta(
                seconds=self.cfg.job_lease_seconds
            )
            return row.cancel_requested

    async def release_unsent(self, session, row):
        cost = Decimal(row.command["reserve_per_call"])
        unsent = row.reserved_credits - row.call_count * cost
        if unsent > 0:
            day = await self.day(session, row.reserved_day)
            day.held -= unsent
            row.reserved_credits -= unsent

    async def finish(self, lease, state, result=None, error_code=None):
        if state not in TERMINAL:
            raise ValueError("Invalid final job state")
        async with self.db.session() as session:
            row = await self.check_lease(session, lease)
            await self.release_unsent(session, row)
            if state == "failed" and row.result.get("completed_batches", 0) > 0:
                state = "partial_failed"
            row.state = "cancelled" if row.cancel_requested and state != "needs_check" else state
            if result is not None:
                row.result = result
            row.error_code, row.lease_until = error_code, None
            if row.result.get("analysis_run_id"):
                from app.features.analysis.models import AnalysisRun

                run = await session.get(AnalysisRun, UUID(row.result["analysis_run_id"]))
                if run and run.job_id == row.id:
                    run.state = row.state
            self.event(session, row, row.state)

    async def cancel(self, actor, job_id):
        async with self.db.session() as session:
            row = await self.owned(session, actor, job_id, lock=True)
            if row.state in {"succeeded", "failed", "cancelled", "partial_failed"}:
                return public_job(row)
            row.cancel_requested = True
            if row.state == "queued":
                await self.release_unsent(session, row)
                row.state = "cancelled"
            self.event(session, row, "cancel_requested")
            return public_job(row)

    async def calls(self, actor, job_id):
        async with self.db.session() as session:
            job = await self.owned(session, actor, job_id)
            rows = await session.execute(
                select(JobStep, UsageCall).join(UsageCall, UsageCall.step_id == JobStep.id)
                .where(JobStep.job_id == job.id).order_by(UsageCall.created_at)
            )
            return {"items": [{"step_id": str(step.id), "step_key": step.step_key,
                               "request_key": step.request_key, "state": step.state,
                               "reserved_credits": credit(call.held_credits)} for step, call in rows]}

    async def reconcile(self, actor, job_id, step_id, decision, note):
        if decision not in {"not_charged", "charged_no_result"} or not 12 <= len(note.strip()) <= 1000:
            raise DomainError(422, "reconciliation_invalid", "需要明确的账单结论及至少12字核对依据")
        target = "reconciled_free" if decision == "not_charged" else "reconciled_charged"
        async with self.db.session() as session:
            job = await self.owned(session, actor, job_id, lock=True)
            step = await session.scalar(select(JobStep).where(JobStep.id == step_id, JobStep.job_id == job.id).with_for_update())
            if step is None:
                raise DomainError(404, "step_not_found", "调用记录不存在")
            if step.state == target:
                return public_job(job)
            if step.state != "unknown" or job.state not in {"needs_check", "partial_failed"}:
                raise DomainError(409, "reconciliation_conflict", "仅能核对尚未解决的未知调用，已确认结论不能修改")
            call = await session.scalar(select(UsageCall).where(UsageCall.step_id == step.id).with_for_update())
            day = await self.day(session, job.reserved_day)
            day.held -= call.held_credits
            if decision == "charged_no_result":
                day.spent += call.held_credits
            step.state = call.state = target
            await session.flush()
            remaining = await session.scalar(select(func.count()).select_from(JobStep).where(JobStep.job_id == job.id, JobStep.state == "unknown"))
            if not remaining:
                job.state = "partial_failed" if job.result.get("completed_batches", 0) else "failed"
                job.error_code, job.lease_until = "provider_reconciled", None
            if job.result.get("analysis_run_id"):
                from app.features.analysis.models import AnalysisRun, AnalysisBatch
                run = await session.get(AnalysisRun, UUID(job.result["analysis_run_id"]))
                if run and run.job_id == job.id:
                    run.state = job.state
                    if step.step_key.startswith("analysis:"):
                        batch = await session.scalar(select(AnalysisBatch).where(AnalysisBatch.run_id == run.id, AnalysisBatch.sequence == int(step.step_key.split(":")[-1])))
                        if batch and batch.state == "needs_check":
                            batch.state, batch.error_code = "failed", "provider_reconciled"
            self.event(session, job, "usage_reconciled", {"step_id": str(step.id), "decision": decision,
                       "note": note.strip(), "actor_id": str(actor.user_id), "reserved_credits": credit(call.held_credits)})
            return public_job(job)

    async def resume_checkpoints(self, actor, job_id):
        async with self.db.session() as session:
            row = await self.owned(session, actor, job_id, lock=True)
            if row.result.get("analysis_run_id"):
                from app.features.analysis.models import AnalysisRun

                run = await session.get(AnalysisRun, UUID(row.result["analysis_run_id"]))
                if run and run.state == "reviewed":
                    raise DomainError(409, "stage_reviewed", "此分析已人工复核，请查看复核后的候选")
            steps = list(await session.scalars(select(JobStep).where(JobStep.job_id == row.id)))
            # Only completed responses can be reused; this cannot add paid calls.
            if (
                row.state != "failed"
                or row.call_count != row.command["calls"]
                or len(steps) != row.call_count
                or any(s.state != "succeeded" for s in steps)
            ):
                raise DomainError(409, "checkpoint_resume_unavailable", "此任务不能仅通过已完成的检查点恢复")
            row.state, row.error_code, row.worker_id, row.lease_until = "queued", None, None, None
            row.cancel_requested = False
            self.event(session, row, "checkpoint_resume")
            return public_job(row)

    async def usage(self, actor):
        async with self.db.session() as session:
            now = await session.scalar(select(func.now()))
            day = await session.get(BudgetDay, now.date())
            return {
                "day": str(now.date()),
                "held_credits": credit(day.held if day else 0),
                "spent_credits": credit(day.spent if day else 0),
                "limit_credits": credit(self.cfg.cloud_daily_limit_credits),
                "cloud_enabled": self.cfg.cloud_enabled,
                "note": "内部预留额度；供应商实际账单以其控制台为准",
            }

    async def events(self, actor, job_id, after):
        async with self.db.session() as session:
            row = await self.owned(session, actor, job_id)
            events = await session.scalars(
                select(JobEvent)
                .where(JobEvent.job_id == row.id, JobEvent.seq > after)
                .order_by(JobEvent.seq)
                .limit(500)
            )
            return [{"seq": e.seq, "event": e.event, "data": e.data} for e in events]

    async def prepare_external(self, lease, key, input_hash):
        if not key or len(key) > 160 or len(input_hash) != 64:
            raise DomainError(422, "invalid_step", "任务阶段引用不正确")
        async with self.db.session() as session:
            row = await self.check_lease(session, lease)
            if row.cancel_requested:
                raise DomainError(409, "cancelled", "任务已取消；不会发起下一次调用")
            step = await session.scalar(
                select(JobStep).where(JobStep.job_id == row.id, JobStep.step_key == key)
            )
            if step:
                if step.input_hash != input_hash:
                    raise DomainError(409, "step_changed", "任务阶段输入已变更")
                if step.state == "succeeded":
                    return step.id, step.request_key, step.response
                raise DomainError(409, "provider_result_unknown", "上次调用的结果未确认，禁止自动重发")
            quote = await session.get(Quote, row.quote_id)
            if quote.config_hash != self.config_hash():
                raise DomainError(409, "worker_config_changed", "模型配置已改变，请重新检查并确认新任务")
            from app.features.sources.models import Source

            self.guard_bulk(await session.get(Source, row.source_id), row.command["calls"])
            if not self.cfg.cloud_enabled:
                raise DomainError(409, "cloud_disabled", "云模型调用尚未启用")
            if row.call_count >= row.command["calls"]:
                raise DomainError(409, "request_limit", "实际请求数量超过已确认的任务检查记录")
            request_key = digest({"job": str(row.id), "step": key, "input": input_hash})
            step = JobStep(
                job_id=row.id,
                step_key=key,
                input_hash=input_hash,
                state="dispatched",
                request_key=request_key,
            )
            session.add(step)
            await session.flush()
            session.add(
                UsageCall(
                    job_id=row.id,
                    step_id=step.id,
                    state="dispatched",
                    held_credits=Decimal(row.command["reserve_per_call"]),
                )
            )
            row.call_count += 1
            self.event(session, row, "provider_dispatched", {"step_key": key})
            return step.id, request_key, None

    async def mark_unknown_run(self, session, job, steps):
        job.state = "partial_failed" if job.result.get("completed_batches", 0) > 0 else "needs_check"
        job.error_code = "provider_result_unknown"
        if not job.result.get("analysis_run_id"):
            return
        from app.features.analysis.models import AnalysisRun, AnalysisBatch

        run = await session.get(AnalysisRun, UUID(job.result["analysis_run_id"]))
        if run is None or run.job_id != job.id:
            raise DomainError(409, "checkpoint_missing", "分析阶段引用失效")
        run.state = job.state
        for step in steps:
            sequence = int(step.step_key.split(":")[-1])
            batch = await session.scalar(
                select(AnalysisBatch).where(
                    AnalysisBatch.run_id == run.id, AnalysisBatch.sequence == sequence
                )
            )
            if batch.state not in {"failed", "needs_check"}:
                run.failed_batches += 1
            batch.state, batch.error_code = "needs_check", "provider_result_unknown"
        job.result = {**job.result, "failed_batches": run.failed_batches}

    async def external_result(self, lease, step_id, response=None, unknown=False):
        async with self.db.session() as session:
            row = await self.check_lease(session, lease)
            step = await session.get(JobStep, step_id)
            if step is None or step.job_id != row.id or step.state != "dispatched":
                raise DomainError(409, "step_conflict", "任务阶段状态已变更")
            call = await session.scalar(select(UsageCall).where(UsageCall.step_id == step.id))
            if unknown:
                step.state, call.state = "unknown", "unknown"
                await self.mark_unknown_run(session, row, [step])
                row.lease_until = None
                await self.release_unsent(session, row)
                self.event(session, row, row.state)
            else:
                if len(json.dumps(response).encode()) > 2 * 1024**2:
                    raise DomainError(422, "provider_response_large", "模型响应超过检查点限制")
                step.state, call.state, step.response = "succeeded", "succeeded", response
                day = await self.day(session, row.reserved_day)
                day.held -= call.held_credits
                day.spent += call.held_credits
                call.provider_usage = response.get("usage", {}) if isinstance(response, dict) else {}
                self.event(session, row, "step_completed", {"step_key": step.step_key})
