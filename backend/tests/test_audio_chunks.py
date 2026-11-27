import hashlib
from io import BytesIO
import wave

from tests.test_sources import source


def wav(ms):
    out = BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(16000)
        file.writeframes(b"\x00\x01" * (16 * ms))
    return out.getvalue()


async def put(client, sid, seq, start, end, data):
    return await client.put(
        f"/api/v1/sources/{sid}/audio-chunks/{seq}",
        params={
            "start_ms": start,
            "end_ms": end,
            "sha256": hashlib.sha256(data).hexdigest(),
            "format": "wav",
        },
        content=data,
    )


async def test_order_missing_retransmission_and_sealed_revision(authorized, settings):
    settings.asr_chunk_target_seconds = 2
    item = await source(authorized, mode="local", sha256="a" * 64, size_bytes=50, duration_ms=3000)
    sid = item["id"]
    second = await put(authorized, sid, 1, 1500, 3000, wav(1500))
    assert second.status_code == 200, second.text
    incomplete = await authorized.post(
        f"/api/v1/sources/{sid}/audio-complete", json={"expected_revision": 0, "last_sequence": 1}
    )
    assert incomplete.status_code == 409
    first = await put(authorized, sid, 0, 0, 2000, wav(2000))
    assert first.status_code == 200
    again = await put(authorized, sid, 0, 0, 2000, wav(2000))
    assert again.json()["id"] == first.json()["id"]
    assert (await put(authorized, sid, 0, 0, 2000, wav(1999))).status_code == 409
    done = await authorized.post(
        f"/api/v1/sources/{sid}/audio-complete", json={"expected_revision": 0, "last_sequence": 1}
    )
    assert done.status_code == 200, done.text
    assert done.json()["revision"] == 1 and done.json()["metadata"]["audio_verified"]
    repeat = await authorized.post(
        f"/api/v1/sources/{sid}/audio-complete", json={"expected_revision": 0, "last_sequence": 1}
    )
    assert repeat.json()["revision_id"] == done.json()["revision_id"]
    assert done.json()["verification"] == "client_reported"


async def test_audio_bytes_decoded_duration_and_file_identity_checked(authorized):
    item = await source(authorized, mode="local", sha256="a" * 64, size_bytes=50, duration_ms=2000)
    sid = item["id"]
    assert (await put(authorized, sid, 0, 0, 2000, b"fake wav")).status_code == 422
    assert (await put(authorized, sid, 0, 0, 2000, wav(800))).status_code == 422
    assert (await put(authorized, sid, 0, 0, 2000, b"X" * (8 * 1024**2 + 1))).status_code == 413
    data = wav(2000)
    wrong = await authorized.put(
        f"/api/v1/sources/{sid}/audio-chunks/0",
        params={"start_ms": 0, "end_ms": 2000, "sha256": "f" * 64, "format": "wav"},
        content=data,
    )
    assert wrong.status_code == 409


async def test_audio_ownership_and_gap_rejected(authorized, settings):
    settings.asr_chunk_target_seconds = 2
    item = await source(authorized, mode="local", sha256="a" * 64, size_bytes=50, duration_ms=3500)
    sid = item["id"]
    assert (await put(authorized, sid, 0, 0, 2000, wav(2000))).status_code == 200
    assert (await put(authorized, sid, 1, 2000, 3500, wav(1500))).status_code == 200
    done = await authorized.post(
        f"/api/v1/sources/{sid}/audio-complete", json={"expected_revision": 0, "last_sequence": 1}
    )
    assert done.status_code == 422
    assert (await authorized.get(f"/api/v1/sources/{sid}/audio-chunks")).status_code == 200
    from uuid import uuid4

    assert (await put(authorized, uuid4(), 0, 0, 1000, wav(1000))).status_code == 404


async def test_early_probe_chunk_is_decoded_before_manifest_is_sealed(authorized, db):
    from uuid import UUID
    from app.features.sources.models import AudioChunk

    item = await source(authorized, mode="local", sha256="a" * 64, size_bytes=50, duration_ms=2000)
    uploaded = await put(authorized, item["id"], 0, 0, 2000, wav(2000))
    cid = UUID(uploaded.json()["id"])
    async with db.session() as session:
        row = await session.get(AudioChunk, cid)
        row.info = {}
    sealed = await authorized.post(
        f"/api/v1/sources/{item['id']}/audio-complete", json={"expected_revision": 0, "last_sequence": 0}
    )
    assert sealed.status_code == 200, sealed.text
    async with db.session() as session:
        row = await session.get(AudioChunk, cid)
        assert row.info["verification"] == "server_decoded" and row.info["decoded_duration_ms"] == 2000
