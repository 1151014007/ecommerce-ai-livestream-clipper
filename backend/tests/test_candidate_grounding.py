from uuid import uuid4
import pytest

from app.contracts import DomainError


SEGMENTS = [
    {"id": "s1", "start_ms": 0, "end_ms": 2000, "text": "先看看这个相机。", "timing_source": "provider_word"},
    {
        "id": "s2",
        "start_ms": 2100,
        "end_ms": 4000,
        "text": "昨天优惠十九元，今天没有确认价格。",
        "timing_source": "provider_word",
    },
]


def candidate(**kwargs):
    return {
        "segment_ids": ["s1"],
        "title": "看看这个相机",
        "reason": "开箱原话完整",
        "category": "unboxing",
        "product_id": None,
        "evidence_quotes": [{"segment_id": "s1", "quote": "看看这个相机"}],
        **kwargs,
    }


def test_grounding_uses_server_boundaries_and_rejects_unknown_ids_and_claims():
    from app.features.analysis.grounding import ground

    item = ground(candidate(), SEGMENTS, [], {"s1", "s2"}, 4000)
    assert item["start_ms"] == 0 and item["end_ms"] == 2000 and item["segment_ids"] == ["s1"]
    for value in [
        candidate(segment_ids=["foreign"]),
        candidate(title="全网第一防水相机"),
        candidate(segment_ids=["s1", "s2"], title="今天十九元"),
    ]:
        with pytest.raises(DomainError):
            ground(value, SEGMENTS, [], {"s1", "s2"}, 4000)
    with pytest.raises(DomainError):
        ground(candidate(), SEGMENTS, [], {"s2"}, 4000)
    with pytest.raises(DomainError):
        ground(candidate(), [{**SEGMENTS[0], "end_ms": -1}], [], {"s1"}, 4000)


def test_cross_product_selection_rejected_and_historical_offer_marked():
    from app.features.analysis.grounding import ground

    products = [
        {
            "id": "p1",
            "sku": "CAM1",
            "name": "相机",
            "keywords": ["相机"],
            "confirmed": True,
            "segment_ids": ["s1"],
        },
        {
            "id": "p2",
            "sku": "CAM2",
            "name": "另一相机",
            "keywords": ["相机"],
            "confirmed": True,
            "segment_ids": ["s2"],
        },
    ]
    with pytest.raises(DomainError):
        ground(candidate(segment_ids=["s1", "s2"]), SEGMENTS, products, {"s1", "s2"}, 4000)
    historical = ground(
        candidate(
            segment_ids=["s2"],
            title="昨天优惠十九元",
            category="offer",
            evidence_quotes=[{"segment_id": "s2", "quote": "昨天优惠十九元"}],
        ),
        SEGMENTS,
        [],
        {"s2"},
        4000,
    )
    assert "historical_offer_unconfirmed" in historical["review_flags"]


def test_deduplication_is_symmetric_for_containment_and_empty_candidates():
    from app.features.analysis.deduplicate import deduplicate

    a = {
        "id": "a",
        "start_ms": 1000,
        "end_ms": 2000,
        "category": "unboxing",
        "product_id": None,
        "rank_score": 60,
    }
    b = {**a, "id": "b", "start_ms": 500, "end_ms": 2500, "rank_score": 80}
    assert deduplicate([a, b]) == deduplicate([b, a]) == [b]
    assert deduplicate([]) == []


def test_batches_own_each_id_once_keep_two_context_rows_and_respect_total_prompt_limit():
    from app.features.analysis.batching import make_batches

    segments = [
        {
            "id": f"s{i}",
            "start_ms": i * 1000,
            "end_ms": i * 1000 + 900,
            "text": "原话" * 1500,
            "timing_source": "provider_word",
        }
        for i in range(12)
    ]
    batches = make_batches(segments, [])
    assert len(batches) > 1
    owned = [sid for batch in batches for sid in batch["owned_ids"]]
    assert owned == [s["id"] for s in segments]
    assert all(sum(len(m["content"]) for m in b["messages"]) <= 12000 for b in batches)
    assert len(batches[1]["context_ids"]) == 2


async def test_product_cas_and_foreign_access(db, settings, user, authorized):
    from tests.test_sources import source

    item = await source(authorized, mode="local", sha256="a" * 64, size_bytes=100, duration_ms=2000)
    response = await authorized.post(
        f"/api/v1/sources/{item['id']}/products",
        json={"sku": "CAM-SJ4000", "name": "SJ4000 运动相机", "keywords": ["相机"], "confirmed": False},
    )
    assert response.status_code == 201, response.text
    product = response.json()
    update = await authorized.patch(
        f"/api/v1/products/{product['id']}",
        json={
            "expected_version": 0,
            "sku": "CAM-SJ4000",
            "name": "SJ4000 运动相机",
            "keywords": ["相机"],
            "confirmed": True,
        },
    )
    assert update.status_code == 200 and update.json()["version"] == 1
    assert (
        await authorized.patch(
            f"/api/v1/products/{product['id']}",
            json={"expected_version": 0, "sku": "CAM-SJ4000", "name": "旧输入", "keywords": []},
        )
    ).status_code == 409
    assert (await authorized.get(f"/api/v1/sources/{uuid4()}/products")).status_code == 404


@pytest.mark.parametrize("failure", ["invalid", "unknown", "cancel"])
async def test_partial_batch_keeps_prior_candidates_and_never_reposts_unknown(
    db, settings, user, authorized, failure, monkeypatch
):
    import json
    from decimal import Decimal
    from uuid import UUID
    from app.contracts import Actor
    from app.features.analysis.service import AnalysisService
    from app.jobs.handlers.analysis import AnalysisHandler
    from app.jobs.service import JobService
    from app.jobs.worker import Worker
    from tests.test_audio_chunks import put, wav
    from tests.test_sources import source

    settings.cloud_enabled = True
    settings.cloud_daily_limit_credits = Decimal(300)
    settings.cloud_max_reserved_credits_per_run = Decimal(300)
    item = await source(authorized, mode="local", sha256="a" * 64, size_bytes=200, duration_ms=4000)
    sid = UUID(item["id"])
    actor = Actor(user.id)
    await put(authorized, sid, 0, 0, 4000, wav(4000))
    await authorized.post(
        f"/api/v1/sources/{sid}/audio-complete", json={"expected_revision": 0, "last_sequence": 0}
    )
    await authorized.put(
        f"/api/v1/sources/{sid}/transcript",
        json={
            "expected_revision_id": None,
            "segments": [
                {"id": "s1", "start_ms": 0, "end_ms": 1800, "text": "商品一介绍" * 1400},
                {"id": "s2", "start_ms": 1900, "end_ms": 3800, "text": "商品二介绍" * 1400},
            ],
        },
    )
    service = AnalysisService(db, settings)
    jobs = JobService(db, settings)
    quote = await service.plan(actor, sid)
    assert quote["requests"] == 2
    job = await jobs.submit(actor, quote["id"], "partial-analysis")

    class Partial:
        count = 0

        async def analyze(self, messages, key):
            self.count += 1
            body = json.loads(messages[-1]["content"])
            owned = body["owned_segment_ids"]
            if self.count == 2 and failure == "unknown":
                raise TimeoutError()
            title = "商品一介绍" if self.count == 1 else "商品二介绍"
            value = {
                "candidates": [
                    candidate(
                        segment_ids=owned if self.count == 1 else ["foreign"], title=title, evidence_quotes=[]
                    )
                ]
            }
            return {"choices": [{"message": {"content": json.dumps(value, ensure_ascii=False)}}]}

    provider = Partial()
    if failure == "cancel":
        original = AnalysisService.apply

        async def cancel_after_commit(*args, **kwargs):
            result = await original(*args, **kwargs)
            await jobs.cancel(actor, job["id"])
            return result

        monkeypatch.setattr(AnalysisService, "apply", cancel_after_commit)
    await Worker(jobs, {"analyze": AnalysisHandler(db, settings, provider)}).run_once(UUID(job["id"]))
    final = await jobs.get(actor, job["id"])
    expected = "cancelled" if failure == "cancel" else "partial_failed"
    assert final["state"] == expected, final
    run = await service.get(actor, UUID(final["result"]["analysis_run_id"]))
    assert len(run["candidates"]) == 1 and run["completed_batches"] == 1
    assert run["state"] == expected
    assert provider.count == (1 if failure == "cancel" else 2)
    assert not await Worker(jobs, {"analyze": AnalysisHandler(db, settings, provider)}).run_once()
    if failure == "unknown":
        assert (await jobs.usage(actor))["held_credits"] == "100"


async def test_product_edit_invalidates_analysis_quote_before_reservation(db, settings, user, authorized):
    from tests.test_transcript_timeline import ready
    from uuid import UUID
    from app.contracts import Actor
    from app.jobs.service import JobService
    from app.features.analysis.service import AnalysisService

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
    response = await authorized.post(
        f"/api/v1/sources/{sid}/products", json={"sku": "CAM1", "name": "相机", "keywords": ["相机"]}
    )
    product = response.json()
    quote = await AnalysisService(db, settings).plan(actor, sid)
    await authorized.patch(
        f"/api/v1/products/{product['id']}",
        json={"expected_version": 0, "sku": "CAM1", "name": "新版商品", "keywords": ["相机"]},
    )
    with pytest.raises(DomainError) as err:
        await JobService(db, settings).submit(actor, quote["id"], "stale-product-quote")
    assert err.value.code == "products_changed"
    assert (await JobService(db, settings).usage(actor))["held_credits"] == "0"


async def test_no_matching_candidates_remains_an_empty_success(db, settings, user, authorized):
    from tests.test_transcript_timeline import ready
    from uuid import UUID
    from app.contracts import Actor
    from app.jobs.service import JobService
    from app.jobs.worker import Worker
    from app.features.analysis.service import AnalysisService
    from app.jobs.handlers.analysis import AnalysisHandler

    item = await ready(authorized, settings)
    sid = UUID(item["id"])
    actor = Actor(user.id)
    await authorized.put(
        f"/api/v1/sources/{sid}/transcript",
        json={
            "expected_revision_id": None,
            "segments": [{"id": "greeting", "start_ms": 0, "end_ms": 1500, "text": "大家早上好。"}],
        },
    )
    service = AnalysisService(db, settings)
    jobs = JobService(db, settings)
    quote = await service.plan(actor, sid)
    job = await jobs.submit(actor, quote["id"], "empty-analysis")

    class Empty:
        async def analyze(self, *args):
            return {"choices": [{"message": {"content": '{"candidates":[]}'}}]}

    await Worker(jobs, {"analyze": AnalysisHandler(db, settings, Empty())}).run_once(UUID(job["id"]))
    final = await jobs.get(actor, job["id"])
    assert final["state"] == "succeeded"
    assert (await service.get(actor, UUID(final["result"]["analysis_run_id"])))["candidates"] == []
