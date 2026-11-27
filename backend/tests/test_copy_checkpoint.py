import json
from uuid import UUID
from app.contracts import Actor, DomainError
from app.features.clips.schemas import ClipDocument
from app.features.clips.service import ClipService
from app.jobs.service import JobService
from app.jobs.worker import Worker
from tests.test_clip_copy_cover import grounded_clip, proposal


async def test_completed_copy_checkpoint_can_be_salvaged_after_manual_edit_without_new_call(
    authorized, db, settings, user, monkeypatch
):
    from app.features.clips.copy import CopyService
    from app.jobs.handlers.clip_copy import CopyHandler

    source, clip = await grounded_clip(authorized, settings)
    actor = Actor(user.id)
    jobs = JobService(db, settings)

    class Fake:
        calls = 0

        async def analyze(self, messages, key):
            self.calls += 1
            return {"choices": [{"message": {"content": json.dumps(proposal(), ensure_ascii=False)}}]}

    fake = Fake()
    service = CopyService(db, settings)
    quote = await service.plan(actor, UUID(clip["id"]), UUID(clip["revision_id"]))
    job = await jobs.submit(actor, quote["id"], "copy-checkpoint")
    original = CopyService.publish
    attempts = 0

    async def interrupted(self, *args, **kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise DomainError(409, "parse_interrupted", "interrupted after response checkpoint")
        return await original(self, *args, **kwargs)

    monkeypatch.setattr(CopyService, "publish", interrupted)
    worker = Worker(jobs, {"copy": CopyHandler(db, settings, fake)})
    await worker.run_once(UUID(job["id"]))
    assert (await jobs.get(actor, job["id"]))["state"] == "failed"
    doc = ClipDocument.model_validate(clip["document"])
    doc.copy_text = "人工修改"
    await ClipService(db, settings).save(
        actor, UUID(source["id"]), doc, UUID(clip["id"]), UUID(clip["revision_id"])
    )
    await jobs.resume_checkpoints(actor, job["id"])
    await worker.run_once(UUID(job["id"]))
    result = await jobs.get(actor, job["id"])
    assert result["state"] == "succeeded" and fake.calls == 1, result
    assert result["result"]["current"] is False
