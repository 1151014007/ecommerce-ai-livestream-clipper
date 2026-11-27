from contextlib import asynccontextmanager
from uuid import UUID
from app.contracts import Actor
from tests.test_render_media import document
from tests.test_sources import upload


async def test_commit_acknowledgement_loss_keeps_verified_files_and_resume_reuses_them(
    authorized, db, settings, user, tmp_path, monkeypatch
):
    import app.features.renders.service as module
    from app.features.renders.models import RenderArtifact
    from app.jobs.service import JobService
    from app.jobs.worker import Worker
    from app.jobs.load import load_handlers

    item, _, _, _ = await upload(authorized, settings, tmp_path)
    doc = document()
    doc["source_id"] = item["id"]
    doc["range"] = {"start_ms": 200, "end_ms": 1500}
    doc["cover_ms"] = 500
    clip = (await authorized.post(f"/api/v1/sources/{item['id']}/clips", json={"document": doc})).json()
    actor = Actor(user.id)
    jobs = JobService(db, settings)
    quote = await module.RenderService(db, settings).plan(actor, UUID(clip["id"]), UUID(clip["revision_id"]))
    job = await jobs.submit(actor, quote["id"], "commit-ack-loss")
    session_factory = db.session
    raised = False
    encodes = 0
    encoder = module.render_media

    @asynccontextmanager
    async def uncertain_commit():
        nonlocal raised
        async with session_factory() as session:
            yield session
            publish = any(isinstance(row, RenderArtifact) for row in session.identity_map.values())
        if publish and not raised:
            raised = True
            raise OSError("Commit acknowledgement lost after durable commit")

    async def count(*args, **kwargs):
        nonlocal encodes
        encodes += 1
        return await encoder(*args, **kwargs)

    monkeypatch.setattr(db, "session", uncertain_commit)
    monkeypatch.setattr(module, "render_media", count)
    worker = Worker(jobs, load_handlers(db, settings))
    await worker.run_once(UUID(job["id"]))
    failed = await jobs.get(actor, job["id"])
    assert failed["state"] == "failed" and raised
    artifact_id = failed["result"]["artifact_id"]
    response = await authorized.get(f"/api/v1/artifacts/{artifact_id}/files/video.mp4")
    assert response.status_code == 200, response.text
    await jobs.resume_checkpoints(actor, job["id"])
    await worker.run_once(UUID(job["id"]))
    final = await jobs.get(actor, job["id"])
    assert final["state"] == "succeeded" and final["result"]["artifact_id"] == artifact_id and encodes == 1
