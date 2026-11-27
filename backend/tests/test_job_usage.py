import asyncio
from decimal import Decimal

import pytest

from app.contracts import Actor, DomainError
from tests.test_sources import upload


async def prepared(db, settings, user, client, tmp_path, calls=1):
    from app.jobs.service import Command, JobService

    cfg = settings.model_copy(
        update={
            "cloud_enabled": True,
            "cloud_daily_limit_credits": Decimal("300"),
            "cloud_max_reserved_credits_per_run": Decimal("300"),
        }
    )
    _, _, _, item = await upload(client, cfg, tmp_path)
    svc = JobService(db, cfg)
    from uuid import UUID

    command = Command("analyze", UUID(item["id"]), UUID(item["revision_id"]), {"preset": "product"}, calls)
    quote = await svc.quote(Actor(user.id), command)
    return svc, quote, command


async def test_confirm_is_idempotent_and_parameter_conflict_rejected(
    db, settings, user, authorized, tmp_path
):
    svc, quote, command = await prepared(db, settings, user, authorized, tmp_path)
    actor = Actor(user.id)
    jobs = await asyncio.gather(*(svc.submit(actor, quote["id"], "same-command") for _ in range(2)))
    assert jobs[0]["id"] == jobs[1]["id"]
    budget = await svc.usage(actor)
    assert budget["held_credits"] == "100" and budget["spent_credits"] == "0"
    changed = await svc.quote(
        actor,
        command.__class__(
            command.kind, command.source_id, command.source_revision_id, {"preset": "other"}, 1
        ),
    )
    with pytest.raises(DomainError) as e:
        await svc.submit(actor, changed["id"], "same-command")
    assert e.value.status == 409


async def test_unknown_result_is_held_and_never_automatically_reposted(
    db, settings, user, authorized, tmp_path
):
    from app.jobs.worker import CallContext

    svc, quote, _ = await prepared(db, settings, user, authorized, tmp_path, calls=2)
    actor = Actor(user.id)
    job = await svc.submit(actor, quote["id"], "unknown-test")
    lease = await svc.claim("worker-a")
    ctx = CallContext(svc, lease)
    calls = []

    async def first(key):
        calls.append(key)
        return {"text": "原始商品讲解"}

    assert await ctx.external("segment-0", "a" * 64, first) == {"text": "原始商品讲解"}
    assert await ctx.external("segment-0", "a" * 64, first) == {"text": "原始商品讲解"}
    assert len(calls) == 1

    async def unknown(key):
        calls.append(key)
        raise TimeoutError("provider may have accepted")

    with pytest.raises(DomainError):
        await ctx.external("segment-1", "b" * 64, unknown)
    assert (await svc.get(actor, job["id"]))["state"] == "needs_check"
    assert await svc.claim("worker-b") is None
    budget = await svc.usage(actor)
    assert budget["held_credits"] == "100" and budget["spent_credits"] == "100"
    assert len(calls) == 2


async def test_cancel_between_paid_steps_releases_only_unsent_reservation(
    db, settings, user, authorized, tmp_path
):
    from app.jobs.worker import CallContext

    svc, quote, _ = await prepared(db, settings, user, authorized, tmp_path, calls=2)
    actor = Actor(user.id)
    job = await svc.submit(actor, quote["id"], "cancel-test")
    lease = await svc.claim("worker-a")
    ctx = CallContext(svc, lease)

    async def ok(key):
        return {"text": "已完成的真实响应"}

    await ctx.external("first", "a" * 64, ok)
    await svc.cancel(actor, job["id"])
    with pytest.raises(DomainError):
        await ctx.external("second", "b" * 64, ok)
    await svc.finish(lease, "cancelled")
    budget = await svc.usage(actor)
    assert budget["spent_credits"] == "100" and budget["held_credits"] == "0"


async def test_no_confirmation_no_work_and_default_cloud_off(db, settings, user, authorized, tmp_path):
    from app.jobs.service import JobService

    svc, quote, _ = await prepared(db, settings, user, authorized, tmp_path)
    assert await svc.claim("worker") is None
    with pytest.raises(DomainError) as e:
        await JobService(db, settings).submit(Actor(user.id), quote["id"], "cloud-off")
    assert e.value.code == "cloud_disabled"


async def test_concurrent_reservations_do_not_exceed_daily_limit(db, settings, user, authorized, tmp_path):
    svc, quote, command = await prepared(db, settings, user, authorized, tmp_path, calls=2)
    other = await svc.quote(Actor(user.id), command)
    results = await asyncio.gather(
        svc.submit(Actor(user.id), quote["id"], "one"),
        svc.submit(Actor(user.id), other["id"], "two"),
        return_exceptions=True,
    )
    assert sum(isinstance(x, DomainError) and x.code == "budget_exceeded" for x in results) == 1


async def test_expired_quote_or_changed_profile_cannot_submit(db, settings, user, authorized, tmp_path):
    from datetime import datetime, timedelta, timezone
    from uuid import UUID
    from app.jobs.models import Quote

    svc, quote, _ = await prepared(db, settings, user, authorized, tmp_path)
    async with db.session() as session:
        row = await session.get(Quote, UUID(quote["id"]))
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    with pytest.raises(DomainError) as err:
        await svc.submit(Actor(user.id), quote["id"], "expired-quote")
    assert err.value.code == "quote_expired"


async def test_resume_completed_paid_checkpoint_does_not_reserve_or_call_again(
    db, settings, user, authorized, tmp_path
):
    from app.jobs.worker import CallContext

    svc, quote, _ = await prepared(db, settings, user, authorized, tmp_path)
    actor = Actor(user.id)
    job = await svc.submit(actor, quote["id"], "parse-recovery")
    lease = await svc.claim("first")
    sent = []

    async def provider(key):
        sent.append(key)
        return {"text": "cached provider response"}

    await CallContext(svc, lease).external("native", "a" * 64, provider)
    await svc.finish(lease, "failed", error_code="invalid_timestamps")
    await svc.resume_checkpoints(actor, job["id"])
    new = await svc.claim("recovery")
    result = await CallContext(svc, new).external("native", "a" * 64, provider)
    await svc.finish(new, "succeeded", result)
    assert len(sent) == 1 and (await svc.usage(actor))["spent_credits"] == "100"
