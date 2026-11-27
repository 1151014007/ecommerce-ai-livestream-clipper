from uuid import UUID
from app.contracts import Actor
from app.features.transcripts.service import TranscriptService
from tests.test_transcript_timeline import ready


async def test_editing_one_sentence_keeps_unmodified_native_words_and_history(db, settings, user, authorized):
    item = await ready(authorized, settings)
    sid = UUID(item["id"])
    actor = Actor(user.id)
    service = TranscriptService(db, settings)
    original = await service.save(
        actor,
        sid,
        None,
        [
            {
                "id": "a",
                "start_ms": 100,
                "end_ms": 500,
                "text": "相机",
                "timing_source": "provider_word",
                "words": [{"start_ms": 100, "end_ms": 500, "text": "相机"}],
                "provenance": {"chunk_ids": ["test-a"]},
            },
            {
                "id": "b",
                "start_ms": 600,
                "end_ms": 1500,
                "text": "打开包装。",
                "timing_source": "provider_word",
                "words": [{"start_ms": 600, "end_ms": 1500, "text": "打开包装。"}],
                "provenance": {"chunk_ids": ["test-b"]},
            },
        ],
        "asr",
    )
    edited = await authorized.put(
        f"/api/v1/sources/{sid}/transcript",
        json={
            "expected_revision_id": original["id"],
            "segments": [
                {"id": "a", "start_ms": 100, "end_ms": 500, "text": "运动相机"},
                {"id": "b", "start_ms": 600, "end_ms": 1500, "text": "打开包装。"},
            ],
        },
    )
    assert edited.status_code == 200
    current = edited.json()
    assert current["segments"][0]["timing_source"] == "manual"
    assert current["segments"][1] == original["segments"][1]
    assert (await service.get(actor, sid, UUID(original["id"])))["segments"] == original["segments"]
