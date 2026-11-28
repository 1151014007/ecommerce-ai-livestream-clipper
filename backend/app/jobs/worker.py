import asyncio
from dataclasses import dataclass
from uuid import uuid4

from app.contracts import DomainError
from app.jobs.models import Job


@dataclass(frozen=True)
class TaskResult:
    state: str
    result: dict


class CallContext:
    def __init__(self, service, lease):
        self.service, self.lease = service, lease

    async def external(self, step_key, input_hash, operation):
        step_id, request_key, checkpoint = await self.service.prepare_external(
            self.lease, step_key, input_hash
        )
        if checkpoint is not None:
            return checkpoint
        try:
            response = await operation(request_key)
            await self.service.external_result(self.lease, step_id, response=response)
            return response
        except BaseException:
            # An interrupted paid submission is ambiguous; no automatic POST retry.
            try:
                await asyncio.shield(self.service.external_result(self.lease, step_id, unknown=True))
            except DomainError:
                pass  # expired lease is reconciled by the next claimant
            raise DomainError(409, "provider_result_unknown", "模型调用结果待核对，已停止后续调用") from None


class Worker:
    def __init__(self, service, handlers, worker_id=None):
        self.service, self.handlers, self.worker_id = service, handlers, worker_id or uuid4().hex

    async def run_once(self, job_id=None):
        lease = await self.service.claim(self.worker_id, job_id=job_id)
        if not lease:
            return False

        async def pulse():
            while True:
                await asyncio.sleep(self.service.cfg.job_heartbeat_seconds)
                await self.service.heartbeat(lease)

        heartbeat = asyncio.create_task(pulse())
        try:
            async with self.service.db.session() as session:
                row = await session.get(Job, lease.job_id)
                command = row.command
            handler = self.handlers.get(command["kind"])
            if handler is None:
                raise DomainError(409, "handler_unavailable", "当前进程未配置此任务处理器")
            result = await handler(CallContext(self.service, lease), command)
            await self.service.finish(
                lease,
                result.state if isinstance(result, TaskResult) else "succeeded",
                result.result if isinstance(result, TaskResult) else result,
            )
        except DomainError as error:
            if error.code != "lease_lost":
                try:
                    state = "needs_check" if error.code == "provider_result_unknown" else ("cancelled" if error.code == "cancelled" else "failed")
                    await self.service.finish(lease, state, error_code=error.code)
                except DomainError as finish_error:
                    # Own dispatch may already have terminalized this lease. A
                    # conflict inherited from another job still needs settling.
                    if finish_error.code != "lease_lost":
                        raise
        except Exception:
            await self.service.finish(lease, "failed", error_code="processing_failed")
        finally:
            heartbeat.cancel()
            try:
                await heartbeat
            except (asyncio.CancelledError, DomainError):
                pass
        return True
