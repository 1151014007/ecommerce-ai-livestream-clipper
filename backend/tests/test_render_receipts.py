from copy import deepcopy
from uuid import uuid4
from tests.test_clip_revisions import fixture


async def test_receipts_are_owner_revision_bound_idempotent_and_never_server_decoded(authorized, settings):
    source, doc = await fixture(authorized, settings)
    clip = (await authorized.post(f"/api/v1/sources/{source['id']}/clips", json={"document": doc})).json()
    files = {
        name: {"sha256": "b" * 64, "size_bytes": 20}
        for name in ("video.mp4", "cover.png", "subtitles.srt", "subtitles.vtt", "copy.md", "edit.json")
    }
    body = {
        "id": str(uuid4()),
        "clip_revision_id": clip["revision_id"],
        "revision_hash": clip["document_hash"],
        "source_sha256": source["sha256"],
        "encoding": "exact_h264_aac",
        "verification": "client_reported",
        "media": {
            "width": 320,
            "height": 180,
            "duration_ms": 1800,
            "video_codec": "h264",
            "audio_codec": "aac",
        },
        "files": files,
    }
    url = f"/api/v1/clips/{clip['id']}/local-receipts"
    result = await authorized.post(url, json=body)
    assert result.status_code == 200, result.text
    assert result.json()["verification"] == "client_reported"
    assert (await authorized.post(url, json=body)).json()["id"] == body["id"]
    changed = deepcopy(body)
    changed["files"]["video.mp4"]["sha256"] = "c" * 64
    assert (await authorized.post(url, json=changed)).status_code == 409
    spoof = deepcopy(body)
    spoof["id"] = str(uuid4())
    spoof["verification"] = "server_decoded"
    assert (await authorized.post(url, json=spoof)).status_code == 422
    spoof = deepcopy(body)
    spoof["id"] = str(uuid4())
    spoof["revision_hash"] = "c" * 64
    assert (await authorized.post(url, json=spoof)).status_code == 409
    spoof = deepcopy(body)
    spoof["id"] = str(uuid4())
    spoof["files"]["../secret"] = spoof["files"].pop("video.mp4")
    assert (await authorized.post(url, json=spoof)).status_code == 422
    current = (await authorized.get(f"/api/v1/clips/{clip['id']}")).json()
    assert current["active_render_id"] is None
    listings = (await authorized.get(url)).json()
    assert len(listings["items"]) == 1
