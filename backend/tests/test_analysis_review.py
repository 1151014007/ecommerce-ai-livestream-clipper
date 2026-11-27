import json
import pytest
from uuid import UUID

from app.contracts import Actor, DomainError
from app.features.analysis.service import AnalysisService
from app.jobs.handlers.analysis import AnalysisHandler
from app.jobs.service import JobService
from app.jobs.worker import Worker
from tests.test_candidate_grounding import candidate
from tests.test_transcript_timeline import ready


async def test_operator_can_repair_a_rejected_title_without_repeating_the_model(
    db, settings, user, authorized
):
    from app.features.analysis.review import ReviewService, ReviewDecision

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
    analyses = AnalysisService(db, settings)
    jobs = JobService(db, settings)
    quote = await analyses.plan(actor, sid)
    job = await jobs.submit(actor, quote["id"], "review-failed-title")

    class OneResponse:
        count = 0

        async def analyze(self, *args):
            self.count += 1
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "candidates": [
                                        candidate(
                                            segment_ids=["camera"], title="无证据标题", evidence_quotes=[]
                                        )
                                    ]
                                },
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            }

    provider = OneResponse()
    await Worker(jobs, {"analyze": AnalysisHandler(db, settings, provider)}).run_once(UUID(job["id"]))
    failed = await jobs.get(actor, job["id"])
    rid = UUID(failed["result"]["analysis_run_id"])
    assert failed["state"] == "failed"
    review = ReviewService(db, settings)
    proposals = await review.proposals(actor, rid)
    assert proposals["items"][0]["validation_error"] == "unsupported_title"
    result = await review.decide(
        actor,
        rid,
        ReviewDecision(
            proposal_id="0:0", expected_revision=0, decision="accept", title="看看这个相机", product_id=None
        ),
    )
    assert result["state"] == "reviewed" and len(result["candidates"]) == 1
    assert result["candidates"][0]["origin"] == "operator_review"
    assert provider.count == 1 and (await jobs.usage(actor))["spent_credits"] == "100"
    with pytest.raises(DomainError) as error:
        await jobs.resume_checkpoints(actor, job["id"])
    assert error.value.code == "stage_reviewed"
