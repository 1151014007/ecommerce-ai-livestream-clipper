import json
from uuid import UUID
from app.contracts import Actor
from app.features.analysis.service import AnalysisService
from app.jobs.handlers.analysis import AnalysisHandler
from app.jobs.service import JobService
from app.jobs.worker import Worker
from tests.test_candidate_grounding import candidate
from tests.test_transcript_timeline import ready


async def test_one_bad_suggestion_does_not_discard_verified_suggestions_in_the_same_response(
    db, settings, user, authorized
):
    item = await ready(authorized, settings)
    sid = UUID(item["id"])
    actor = Actor(user.id)
    await authorized.put(
        f"/api/v1/sources/{sid}/transcript",
        json={
            "expected_revision_id": None,
            "segments": [{"id": "camera", "start_ms": 0, "end_ms": 1500, "text": "看看这个相机。"}],
        },
    )
    service = AnalysisService(db, settings)
    jobs = JobService(db, settings)
    quote = await service.plan(actor, sid)
    job = await jobs.submit(actor, quote["id"], "one-invalid-item")

    class Mixed:
        async def analyze(self, *args):
            values = [
                candidate(segment_ids=["camera"], evidence_quotes=[]),
                candidate(segment_ids=["camera"], title="全网最强相机", evidence_quotes=[]),
            ]
            return {
                "choices": [{"message": {"content": json.dumps({"candidates": values}, ensure_ascii=False)}}]
            }

    await Worker(jobs, {"analyze": AnalysisHandler(db, settings, Mixed())}).run_once(UUID(job["id"]))
    final = await jobs.get(actor, job["id"])
    assert final["state"] == "partial_failed"
    run = await service.get(actor, UUID(final["result"]["analysis_run_id"]))
    assert len(run["candidates"]) == 1 and run["candidates"][0]["title"] == "看看这个相机"
