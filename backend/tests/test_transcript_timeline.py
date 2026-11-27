from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from app.contracts import Actor, DomainError
from tests.test_audio_chunks import put, wav
from tests.test_sources import source


def test_overlap_words_are_deduplicated_in_relative_time_without_pts_added_twice():
    from app.features.transcripts.timeline import normalize_batches

    ref = {"id": str(uuid4()), "revision_id": str(uuid4()), "duration_ms": 3000, "container_start_ms": 4936}
    batches = [
        {
            "sequence": 0,
            "start_ms": 0,
            "end_ms": 2000,
            "chunk_id": "a",
            "normalized": {
                "timing_level": "provider_word",
                "spans": [
                    {"start_ms": 100, "end_ms": 800, "text": "开箱", "timing_source": "provider_word"},
                    {"start_ms": 1600, "end_ms": 1900, "text": "看看", "timing_source": "provider_word"},
                ],
            },
        },
        {
            "sequence": 1,
            "start_ms": 1500,
            "end_ms": 3000,
            "chunk_id": "b",
            "normalized": {
                "timing_level": "provider_word",
                "spans": [
                    {"start_ms": 100, "end_ms": 400, "text": "看看", "timing_source": "provider_word"},
                    {"start_ms": 500, "end_ms": 1100, "text": "相机。", "timing_source": "provider_word"},
                ],
            },
        },
    ]
    result = normalize_batches(list(reversed(batches)), ref)
    text = "".join(s["text"] for s in result)
    assert text.count("看看") == 1 and text.endswith("相机。")
    assert result[0]["start_ms"] == 100 and result[-1]["end_ms"] == 2600
    assert all(s["end_ms"] <= 3000 for s in result)
    assert result == normalize_batches(batches, ref)


def test_coarse_timing_silence_and_invalid_ranges_are_explicit():
    from app.features.transcripts.timeline import normalize_batches

    ref = {"id": str(uuid4()), "revision_id": str(uuid4()), "duration_ms": 2000}
    silent = {
        "sequence": 0,
        "start_ms": 0,
        "end_ms": 2000,
        "chunk_id": "a",
        "normalized": {"timing_level": "none", "spans": []},
    }
    assert normalize_batches([silent], ref) == []
    coarse = {
        **silent,
        "normalized": {
            "timing_level": "chunk",
            "spans": [{"start_ms": 0, "end_ms": 2000, "text": "只有文本", "timing_source": "chunk"}],
        },
    }
    result = normalize_batches([coarse], ref)
    assert result[0]["timing_source"] == "chunk" and result[0]["words"] == []
    with pytest.raises(DomainError):
        normalize_batches([{**coarse, "end_ms": 3000}], ref)


async def ready(authorized, settings):
    settings.cloud_enabled = True
    settings.cloud_daily_limit_credits = Decimal(300)
    settings.cloud_max_reserved_credits_per_run = Decimal(300)
    item = await source(authorized, mode="local", sha256="a" * 64, size_bytes=200, duration_ms=2000)
    await put(authorized, item["id"], 0, 0, 2000, wav(2000))
    done = await authorized.post(
        f"/api/v1/sources/{item['id']}/audio-complete", json={"expected_revision": 0, "last_sequence": 0}
    )
    assert done.status_code == 200
    return done.json()


async def test_manual_revision_cas_and_quote_guard(db, settings, user, authorized):
    item = await ready(authorized, settings)
    sid = item["id"]
    quote = await authorized.post(f"/api/v1/sources/{sid}/transcript/quote", json={})
    assert quote.status_code == 200, quote.text
    doc = {
        "expected_revision_id": None,
        "segments": [{"id": "manual-one", "start_ms": 0, "end_ms": 1500, "text": "人工核对的讲解。"}],
    }
    saved = await authorized.put(f"/api/v1/sources/{sid}/transcript", json=doc)
    assert saved.status_code == 200, saved.text
    assert saved.json()["origin"] == "manual" and saved.json()["segments"][0]["timing_source"] == "manual"
    assert (await authorized.put(f"/api/v1/sources/{sid}/transcript", json=doc)).status_code == 409
    stale = await authorized.post(
        "/api/v1/jobs",
        json={"quote_id": quote.json()["id"]},
        headers={"Idempotency-Key": "stale-transcript-guard"},
    )
    assert stale.status_code == 409


async def test_existing_paid_response_is_reused_without_a_new_submission(db, settings, user, authorized):
    from app.features.transcripts.service import TranscriptService
    from app.jobs.service import JobService, Command, digest
    from app.jobs.worker import CallContext, Worker
    from app.jobs.handlers.asr import ASRHandler
    from app.features.sources.models import AudioChunk
    from sqlalchemy import select

    item = await ready(authorized, settings)
    actor = Actor(user.id)
    sid = UUID(item["id"])
    jobs = JobService(db, settings)
    async with db.session() as session:
        chunk = await session.scalar(select(AudioChunk).where(AudioChunk.source_id == sid))
    early = await jobs.quote(
        actor, Command("transcribe", sid, UUID(item["revision_id"]), {"chunk_id": str(chunk.id)}, 1)
    )
    job = await jobs.submit(actor, early["id"], "early-probe")
    lease = await jobs.claim("early")
    assert str(lease.job_id) == job["id"]

    async def provider(key):
        return {
            "output": {
                "text": "真实讲解。",
                "sentence": {
                    "sentence_end": True,
                    "words": [{"begin_time": 100, "end_time": 1500, "text": "真实讲解。"}],
                },
            }
        }

    await CallContext(jobs, lease).external(
        "asr:" + str(chunk.id), digest({"audio": chunk.sha256, "model": settings.asr_model}), provider
    )
    await jobs.finish(lease, "succeeded")
    transcripts = TranscriptService(db, settings)
    quote = await transcripts.plan(actor, sid)
    assert quote["requests"] == 0
    full = await jobs.submit(actor, quote["id"], "full-transcript")

    class NeverCall:
        async def transcribe(self, *args):
            raise AssertionError("Cached input must not call the provider")

    await Worker(jobs, {"transcribe": ASRHandler(db, settings, NeverCall())}).run_once(UUID(full["id"]))
    assert (await jobs.get(actor, full["id"]))["state"] == "succeeded"
    result = await transcripts.get(actor, sid)
    assert result["segments"][0]["start_ms"] == 100 and result["origin"] == "asr"
    assert (await jobs.usage(actor))["spent_credits"] == "100"


async def test_second_chunk_unknown_blocks_restart_without_recalling_first(db, settings, user, authorized):
    from app.features.transcripts.service import TranscriptService
    from app.jobs.service import JobService
    from app.jobs.worker import Worker
    from app.jobs.handlers.asr import ASRHandler

    settings.cloud_enabled = True
    settings.asr_chunk_target_seconds = 2
    settings.cloud_daily_limit_credits = Decimal(300)
    settings.cloud_max_reserved_credits_per_run = Decimal(300)
    item = await source(authorized, mode="local", sha256="b" * 64, size_bytes=200, duration_ms=3000)
    await put(authorized, item["id"], 0, 0, 2000, wav(2000))
    await put(authorized, item["id"], 1, 1500, 3000, wav(1500))
    await authorized.post(
        f"/api/v1/sources/{item['id']}/audio-complete", json={"expected_revision": 0, "last_sequence": 1}
    )
    actor = Actor(user.id)
    sid = UUID(item["id"])
    jobs = JobService(db, settings)
    transcripts = TranscriptService(db, settings)
    quote = await transcripts.plan(actor, sid)
    job = await jobs.submit(actor, quote["id"], "partial-asr")

    class Partial:
        count = 0

        async def transcribe(self, *args):
            self.count += 1
            if self.count == 2:
                raise TimeoutError()
            return {
                "output": {
                    "text": "开箱",
                    "sentence": {"words": [{"text": "开箱", "begin_time": 100, "end_time": 900}]},
                }
            }

    provider = Partial()
    await Worker(jobs, {"transcribe": ASRHandler(db, settings, provider)}).run_once(UUID(job["id"]))
    assert (await jobs.get(actor, job["id"]))["state"] == "needs_check"
    assert not await Worker(jobs, {"transcribe": ASRHandler(db, settings, provider)}).run_once()
    with pytest.raises(DomainError) as error:
        await transcripts.plan(actor, sid)
    assert error.value.code == "provider_result_unknown" and provider.count == 2
    assert (await jobs.usage(actor))["held_credits"] == "100"


async def test_literal_search_is_owner_scoped_and_uses_current_revision(authorized, settings):
    item = await ready(authorized, settings)
    sid = item["id"]
    saved = await authorized.put(
        f"/api/v1/sources/{sid}/transcript",
        json={
            "expected_revision_id": None,
            "segments": [
                {"id": "one", "start_ms": 0, "end_ms": 500, "text": "100%真实讲解"},
                {"id": "two", "start_ms": 600, "end_ms": 1500, "text": "其他讲解"},
            ],
        },
    )
    assert saved.status_code == 200
    result = await authorized.get(f"/api/v1/sources/{sid}/transcript/search", params={"q": "%"})
    assert result.status_code == 200, result.text
    assert [s["id"] for s in result.json()["items"]] == ["one"]


async def test_asr_publication_after_cancellation_is_rejected_atomically(db, settings, user, authorized):
    from app.features.transcripts.service import TranscriptService
    from app.jobs.service import JobService

    item = await ready(authorized, settings)
    actor = Actor(user.id)
    sid = UUID(item["id"])
    svc = TranscriptService(db, settings)
    jobs = JobService(db, settings)
    quote = await svc.plan(actor, sid)
    job = await jobs.submit(actor, quote["id"], "cancel-publication")
    lease = await jobs.claim("worker")
    await jobs.cancel(actor, job["id"])
    with pytest.raises(DomainError) as error:
        await svc.save(actor, sid, None, [], "asr", lease=lease)
    assert error.value.code == "cancelled"
    with pytest.raises(DomainError) as absent:
        await svc.get(actor, sid)
    assert absent.value.status == 404


async def test_published_stage_replay_returns_its_revision_without_overwriting_manual_head(
    db, settings, user, authorized
):
    from app.features.transcripts.service import TranscriptService
    from app.features.transcripts.schemas import ManualTranscript
    from app.jobs.service import JobService

    item = await ready(authorized, settings)
    actor = Actor(user.id)
    sid = UUID(item["id"])
    svc = TranscriptService(db, settings)
    jobs = JobService(db, settings)
    quote = await svc.plan(actor, sid)
    await jobs.submit(actor, quote["id"], "stage-checkpoint")
    lease = await jobs.claim("worker")
    published = await svc.save(actor, sid, None, [], "asr", lease=lease)
    edited = await svc.manual(
        actor,
        sid,
        ManualTranscript(
            expected_revision_id=UUID(published["id"]),
            segments=[{"id": "human", "start_ms": 0, "end_ms": 1000, "text": "人工确认"}],
        ),
    )
    replayed = await svc.save(actor, sid, None, [], "asr", lease=lease)
    assert replayed["id"] == published["id"]
    assert (await svc.get(actor, sid))["id"] == edited["id"]
