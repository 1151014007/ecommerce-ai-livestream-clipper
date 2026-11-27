from copy import deepcopy
from uuid import UUID, uuid4
import pytest
from app.contracts import Actor
from tests.test_transcript_timeline import ready


async def fixture(authorized, settings):
    source = await ready(authorized, settings)
    doc = {
        "source_id": source["id"],
        "range": {"start_ms": 100, "end_ms": 1900},
        "ratio": "original",
        "crop_center": {"x": 0.5, "y": 0.5},
        "title": "真实相机开箱",
        "cover_ms": 800,
        "cues": [
            {"id": "a", "start_ms": 0, "end_ms": 500, "text": "相机\r\n开箱"},
            {"id": "b", "start_ms": 1600, "end_ms": 2200, "text": "包装"},
        ],
    }
    return source, doc


async def test_reopen_revision_history_cas_and_cue_trim(authorized, settings):
    source, doc = await fixture(authorized, settings)
    result = await authorized.post(f"/api/v1/sources/{source['id']}/clips", json={"document": doc})
    assert result.status_code == 200, result.text
    clip = result.json()
    first = clip["revision_id"]
    assert clip["document"]["cues"] == [
        {"id": "a", "start_ms": 100, "end_ms": 500, "text": "相机\n开箱"},
        {"id": "b", "start_ms": 1600, "end_ms": 1900, "text": "包装"},
    ]
    doc = clip["document"]
    doc["range"]["start_ms"] = 300
    doc["ratio"] = "9:16"
    doc["crop_center"]["x"] = 0.8
    updated = await authorized.put(
        f"/api/v1/clips/{clip['id']}", json={"expected_revision_id": first, "document": doc}
    )
    assert updated.status_code == 200, updated.text
    latest = updated.json()
    assert latest["number"] == 2
    assert (await authorized.get(f"/api/v1/clips/{clip['id']}")).json()["document"] == latest["document"]
    old = (await authorized.get(f"/api/v1/clips/{clip['id']}/revisions/{first}")).json()
    assert old["document"]["range"]["start_ms"] == 100
    assert (
        await authorized.put(
            f"/api/v1/clips/{clip['id']}", json={"expected_revision_id": first, "document": doc}
        )
    ).status_code == 409
    adopted = await authorized.post(
        f"/api/v1/clips/{clip['id']}/revisions/{first}/adopt",
        json={"expected_revision_id": latest["revision_id"]},
    )
    assert adopted.json()["number"] == 3
    assert adopted.json()["document"] == old["document"]


@pytest.mark.parametrize(
    "changes",
    [
        {"range": {"start_ms": 0, "end_ms": 0}},
        {"range": {"start_ms": 1000, "end_ms": 500}},
        {"range": {"start_ms": 0, "end_ms": 61000}},
        {"range": {"start_ms": 0, "end_ms": 999999}},
        {"cover_ms": 1950},
        {"crop_center": {"x": 2, "y": 0.5}},
        {"ratio": "16:9"},
    ],
)
async def test_invalid_clip_is_rejected(authorized, settings, changes):
    source, doc = await fixture(authorized, settings)
    doc.update(changes)
    assert (
        await authorized.post(f"/api/v1/sources/{source['id']}/clips", json={"document": doc})
    ).status_code == 422


async def test_late_output_remains_old_revision_candidate_and_any_edit_invalidates(
    authorized, settings, db, user
):
    from app.features.clips.service import ClipService

    source, doc = await fixture(authorized, settings)
    clip = (await authorized.post(f"/api/v1/sources/{source['id']}/clips", json={"document": doc})).json()
    service = ClipService(db, settings)
    actor = Actor(user.id)
    cid = UUID(clip["id"])
    rid = UUID(clip["revision_id"])
    first = await service.record_output(actor, cid, rid, "render", {"artifact_id": str(uuid4())})
    assert first["adopted"]
    async with db.session() as session:
        from app.features.clips.models import Clip

        row = await session.get(Clip, cid)
        row.approved_revision_id = rid
    edit = deepcopy(clip["document"])
    edit["title"] = "新的原话标题"
    current = (
        await authorized.put(
            f"/api/v1/clips/{cid}", json={"expected_revision_id": str(rid), "document": edit}
        )
    ).json()
    assert current["active_render_id"] is None and current["approved_revision_id"] is None
    late = await service.record_output(actor, cid, rid, "render", {"artifact_id": str(uuid4())})
    assert not late["adopted"]
    assert (await service.get(actor, cid))["revision_id"] == current["revision_id"]
    foreign = await authorized.get(f"/api/v1/clips/{uuid4()}")
    assert foreign.status_code == 404


def test_subtitles_are_relative_without_changing_source_ms():
    from app.features.clips.service import relative_cues

    doc = {
        "range": {"start_ms": 19160, "end_ms": 20360},
        "cues": [{"id": "a", "start_ms": 19160, "end_ms": 20000, "text": "This is the box."}],
    }
    result = relative_cues(doc)
    assert result[0]["start_ms"] == 0 and result[0]["end_ms"] == 840
    assert doc["cues"][0]["start_ms"] == 19160
