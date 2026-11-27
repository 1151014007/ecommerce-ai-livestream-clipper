import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
import sys

import pytest

from app.contracts import Actor, DomainError
from tests.test_job_usage import prepared


async def child(db, worker, crash=False, mode=None):
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "tests.job_process",
        db.schema,
        worker,
        *([mode or "crash"] if crash else []),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={**os.environ, "CLIPPER_TEST_DB_URL": db.engine.url.render_as_string(hide_password=False)},
    )
    stdout, stderr = await asyncio.wait_for(process.communicate(), 25)
    assert process.returncode == (7 if crash else 0), stderr.decode()[-300:]
    return json.loads(stdout)


async def test_two_processes_cannot_claim_same_job(db, settings, user, authorized, tmp_path):
    svc, quote, _ = await prepared(db, settings, user, authorized, tmp_path)
    job = await svc.submit(Actor(user.id), quote["id"], "claim-test")
    claims = await asyncio.gather(child(db, "process-one"), child(db, "process-two"))
    assert [x["job_id"] for x in claims].count(job["id"]) == 1
    assert [x["job_id"] for x in claims].count(None) == 1


async def test_crashed_process_lease_recoverable_but_old_fence_rejected(
    db, settings, user, authorized, tmp_path
):
    from app.jobs.models import Job
    from app.jobs.service import Lease

    svc, quote, _ = await prepared(db, settings, user, authorized, tmp_path)
    job = await svc.submit(Actor(user.id), quote["id"], "crash-test")
    assert (await child(db, "crashed", crash=True))["job_id"] == job["id"]
    from uuid import UUID

    async with db.session() as s:
        row = await s.get(Job, UUID(job["id"]))
        old = Lease(row.id, row.worker_id, row.fence, row.lease_until)
        row.lease_until = datetime.now(timezone.utc) - timedelta(seconds=1)
    recovered = await svc.claim("recovery")
    assert recovered.job_id == old.job_id and recovered.fence > old.fence
    with pytest.raises(DomainError) as e:
        await svc.finish(old, "succeeded")
    assert e.value.code == "lease_lost"
    await svc.finish(recovered, "succeeded")


async def test_real_crash_after_dispatch_blocks_repost_and_releases_unsent(
    db, settings, user, authorized, tmp_path
):
    from app.jobs.models import Job
    from uuid import UUID

    svc, quote, _ = await prepared(db, settings, user, authorized, tmp_path, calls=2)
    actor = Actor(user.id)
    job = await svc.submit(actor, quote["id"], "dispatch-crash")
    assert (await child(db, "dispatched", crash=True, mode="crash-dispatch"))["job_id"] == job["id"]
    async with db.session() as session:
        row = await session.get(Job, UUID(job["id"]))
        row.lease_until = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert await svc.claim("must-not-repost") is None
    assert (await svc.get(actor, job["id"]))["state"] == "needs_check"
    assert (await svc.usage(actor))["held_credits"] == "100"


async def test_bounded_verifier_claims_only_its_own_job(db, settings, user, authorized, tmp_path):
    from uuid import UUID

    svc, quote, command = await prepared(db, settings, user, authorized, tmp_path)
    actor = Actor(user.id)
    first = await svc.submit(actor, quote["id"], "unrelated-queued")
    second_quote = await svc.quote(actor, command)
    second = await svc.submit(actor, second_quote["id"], "bounded-only")
    lease = await svc.claim("verifier", job_id=UUID(second["id"]))
    assert str(lease.job_id) == second["id"]
    assert (await svc.get(actor, first["id"]))["state"] == "queued"
