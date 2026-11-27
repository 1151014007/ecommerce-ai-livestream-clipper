from datetime import datetime, timedelta, timezone
import json
from uuid import UUID
import pytest
from app.contracts import Actor, DomainError
from app.features.clips.schemas import ClipDocument
from app.features.clips.service import ClipService
from app.jobs.service import JobService
from app.jobs.worker import Worker
from tests.test_transcript_timeline import ready
from tests.test_sources import upload


async def grounded_clip(client, cfg):
    source = await ready(client, cfg)
    transcript = (
        await client.put(
            f"/api/v1/sources/{source['id']}/transcript",
            json={
                "expected_revision_id": None,
                "segments": [{"id": "a", "start_ms": 0, "end_ms": 1800, "text": "打开相机包装。"}],
            },
        )
    ).json()
    doc = {
        "source_id": source["id"],
        "transcript_revision_id": transcript["id"],
        "segment_ids": ["a"],
        "title": "打开相机包装。",
        "range": {"start_ms": 0, "end_ms": 1900},
        "cover_ms": 500,
        "cues": [{"id": "a", "start_ms": 0, "end_ms": 1800, "text": "打开相机包装。"}],
    }
    response = await client.post(f"/api/v1/sources/{source['id']}/clips", json={"document": doc})
    assert response.status_code == 200, response.text
    return source, response.json()


def proposal(text="打开相机包装，查看开箱过程。"):
    return {
        "titles": ["打开相机包装。"],
        "text": text,
        "references": [{"segment_id": "a", "quote": "打开相机包装。"}],
    }


def test_nonexistent_price_offer_and_date_are_flagged_not_confirmed():
    from app.features.clips.copy import review_copy

    reviewed = review_copy(
        proposal("2026年11月27日活动，到手价99元，限时包邮。"), [{"id": "a", "text": "打开相机包装。"}]
    )
    assert "unsupported_claim" in reviewed["flags"] and reviewed["requires_review"]
    assert reviewed.get("confirmed") is not True
    with pytest.raises(DomainError):
        review_copy(
            {**proposal(), "references": [{"segment_id": "unknown", "quote": "99元"}]},
            [{"id": "a", "text": "打开相机包装。"}],
        )


def test_copy_does_not_treat_numeric_substrings_or_stitched_titles_as_supported():
    from app.features.clips.copy import review_copy

    value = {
        "titles": ["原价99元。"],
        "text": "9元。",
        "references": [{"segment_id": "a", "quote": "原价99元。"}],
    }
    assert "unsupported_claim" in review_copy(value, [{"id": "a", "text": "原价99元。"}])["flags"]
    value = {
        "titles": ["第一句。第二句。"],
        "text": "查看过程。",
        "references": [{"segment_id": "a", "quote": "第一句。"}, {"segment_id": "b", "quote": "第二句。"}],
    }
    assert (
        "unsupported_title"
        in review_copy(value, [{"id": "a", "text": "第一句。"}, {"id": "b", "text": "第二句。"}])["flags"]
    )


async def test_copy_late_result_is_a_candidate_and_never_overwrites_manual_edit(
    authorized, db, settings, user
):
    from app.features.clips.copy import CopyService
    from app.jobs.handlers.clip_copy import CopyHandler

    source, clip = await grounded_clip(authorized, settings)
    actor = Actor(user.id)
    service = CopyService(db, settings)
    jobs = JobService(db, settings)
    quote = await service.plan(actor, UUID(clip["id"]), UUID(clip["revision_id"]))
    assert quote["requests"] == 1
    job = await jobs.submit(actor, quote["id"], "copy-late")

    class Fake:
        calls = 0

        async def analyze(self, messages, key):
            self.calls += 1
            doc = ClipDocument.model_validate(clip["document"])
            doc.copy_text = "人工先写好的文案"
            await ClipService(db, settings).save(
                actor, UUID(source["id"]), doc, UUID(clip["id"]), UUID(clip["revision_id"])
            )
            return {"choices": [{"message": {"content": json.dumps(proposal(), ensure_ascii=False)}}]}

    fake = Fake()
    await Worker(jobs, {"copy": CopyHandler(db, settings, fake)}).run_once(UUID(job["id"]))
    result = await jobs.get(actor, job["id"])
    assert result["state"] == "succeeded", result
    items = (await authorized.get(f"/api/v1/clips/{clip['id']}/outputs?kind=copy")).json()["items"]
    assert len(items) == 1 and items[0]["current"] is False and fake.calls == 1
    current = await ClipService(db, settings).get(actor, UUID(clip["id"]))
    assert current["document"]["copy"] == "人工先写好的文案"
    rejected = await authorized.post(
        f"/api/v1/clips/{clip['id']}/copy/{items[0]['id']}/adopt",
        json={
            "expected_revision_id": current["revision_id"],
            "title": "打开相机包装。",
            "text": "打开相机包装，查看开箱过程。",
            "acknowledged": True,
        },
    )
    assert rejected.status_code == 409


async def test_copy_adoption_rechecks_facts_and_creates_new_revision_and_quote_expires(
    authorized, db, settings, user
):
    from app.features.clips.copy import CopyService
    from app.jobs.handlers.clip_copy import CopyHandler
    from app.jobs.models import Quote

    _, clip = await grounded_clip(authorized, settings)
    actor = Actor(user.id)
    service = CopyService(db, settings)
    jobs = JobService(db, settings)

    class Fake:
        async def analyze(self, messages, key):
            return {
                "choices": [
                    {"message": {"content": json.dumps(proposal("2026年活动价99元包邮"), ensure_ascii=False)}}
                ]
            }

    quote = await service.plan(actor, UUID(clip["id"]), UUID(clip["revision_id"]))
    job = await jobs.submit(actor, quote["id"], "copy-review")
    await Worker(jobs, {"copy": CopyHandler(db, settings, Fake())}).run_once(UUID(job["id"]))
    result = await jobs.get(actor, job["id"])
    assert result["state"] == "succeeded", result
    output = result["result"]["output_id"]
    url = f"/api/v1/clips/{clip['id']}/copy/{output}/adopt"
    body = {
        "expected_revision_id": clip["revision_id"],
        "title": "打开相机包装。",
        "text": "2026年活动价99元包邮",
        "acknowledged": True,
    }
    assert (await authorized.post(url, json=body)).status_code == 409
    body["text"] = "打开相机包装，查看开箱过程。"
    accepted = await authorized.post(url, json=body)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["number"] == 2 and accepted.json()["document"]["copy"] == body["text"]
    expired = await service.plan(actor, UUID(clip["id"]), UUID(accepted.json()["revision_id"]))
    async with db.session() as session:
        row = await session.get(Quote, UUID(expired["id"]))
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    with pytest.raises(DomainError) as error:
        await jobs.submit(actor, expired["id"], "expired-copy")
    assert error.value.code == "quote_expired"


async def test_cover_is_a_real_video_frame_and_edit_makes_old_cover_historical(
    authorized, db, settings, user, tmp_path
):
    from app.features.clips.cover import CoverService
    from app.jobs.load import load_handlers

    item, _, _, _ = await upload(authorized, settings, tmp_path)
    doc = {
        "source_id": item["id"],
        "title": "真实取帧",
        "range": {"start_ms": 0, "end_ms": 1900},
        "cover_ms": 200,
        "cues": [],
    }
    clip = (await authorized.post(f"/api/v1/sources/{item['id']}/clips", json={"document": doc})).json()
    actor = Actor(user.id)
    jobs = JobService(db, settings)
    service = CoverService(db, settings)
    quote = await service.plan(actor, UUID(clip["id"]), UUID(clip["revision_id"]))
    assert quote["requests"] == 0
    job = await jobs.submit(actor, quote["id"], "actual-cover")
    await Worker(jobs, load_handlers(db, settings)).run_once(UUID(job["id"]))
    result = await jobs.get(actor, job["id"])
    assert result["state"] == "succeeded", result
    artifact = result["result"]["artifact_id"]
    image = await authorized.get(f"/api/v1/artifacts/{artifact}/files/cover.png")
    assert image.status_code == 200 and image.content.startswith(b"\x89PNG")
    from PIL import Image
    from io import BytesIO
    import subprocess

    expected = tmp_path / "reference.png"
    subprocess.run(
        [
            settings.ffmpeg_bin,
            "-v",
            "error",
            "-y",
            "-ss",
            "0.200",
            "-i",
            str(tmp_path / "source.mp4"),
            "-frames:v",
            "1",
            str(expected),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    left = Image.open(BytesIO(image.content)).convert("RGB")
    right = Image.open(expected).convert("RGB")
    assert (
        left.size == right.size
        and sum(abs(a - b) for a, b in zip(left.tobytes(), right.tobytes())) / len(left.tobytes()) < 1
    )
    updated = clip["document"]
    updated["cover_ms"] = 1200
    updated["cover_text"] = "新的封面文字"
    saved = await authorized.put(
        f"/api/v1/clips/{clip['id']}", json={"expected_revision_id": clip["revision_id"], "document": updated}
    )
    assert saved.status_code == 200
    outputs = (await authorized.get(f"/api/v1/clips/{clip['id']}/outputs?kind=cover")).json()["items"]
    assert outputs[0]["current"] is False
