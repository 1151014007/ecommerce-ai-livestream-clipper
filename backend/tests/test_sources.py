import hashlib
from uuid import uuid4

from app.contracts import Actor
from app.core.security import hash_password
from app.models import User
from tests.media_helpers import video


async def source(client, **kwargs):
    r = await client.post(
        "/api/v1/sources",
        json={
            "name": "运动相机讲解",
            "mode": "uploaded",
            "filename": "live.mp4",
            "rights": {"status": "self_owned"},
            **kwargs,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


async def upload(client, cfg, tmp_path):
    data = video(tmp_path / "source.mp4", cfg)
    item = await source(client)
    digest = hashlib.sha256(data).hexdigest()
    r = await client.post(
        f"/api/v1/sources/{item['id']}/uploads",
        json={"size_bytes": len(data), "sha256": digest, "expected_revision": 0},
    )
    assert r.status_code == 201, r.text
    up = r.json()
    part = await client.put(f"/api/v1/uploads/{up['id']}/parts/0", content=data)
    assert part.status_code == 200, part.text
    done = await client.post(f"/api/v1/uploads/{up['id']}/complete", json={"sha256": digest})
    assert done.status_code == 200, done.text
    return item, up, data, done.json()


async def test_unauthenticated_sources_rejected(client):
    assert (await client.get("/api/v1/sources")).status_code == 401
    assert (await client.post("/api/v1/sources", json={})).status_code == 401


async def test_upload_roundtrip_actual_probe_range_and_idempotency(authorized, settings, tmp_path):
    item, up, data, done = await upload(authorized, settings, tmp_path)
    assert done["duration_ms"] == 2000
    assert done["metadata"]["width"] == 320 and done["verification"] == "server_decoded"
    assert done["revision"] == 1 and "storage_key" not in str(done)
    repeat = await authorized.put(f"/api/v1/uploads/{up['id']}/parts/0", content=data)
    assert repeat.status_code == 200 and repeat.json()["sha256"] == hashlib.sha256(data).hexdigest()
    again = await authorized.post(
        f"/api/v1/uploads/{up['id']}/complete", json={"sha256": hashlib.sha256(data).hexdigest()}
    )
    assert again.status_code == 200 and again.json()["revision_id"] == done["revision_id"]
    media = await authorized.get(f"/api/v1/sources/{item['id']}/media", headers={"Range": "bytes=0-31"})
    assert media.status_code == 206 and media.content == data[:32]
    assert media.headers["content-range"] == f"bytes 0-31/{len(data)}"
    assert media.headers["accept-ranges"] == "bytes"
    assert (
        await authorized.get(f"/api/v1/sources/{item['id']}/media", headers={"Range": f"bytes={len(data)}-"})
    ).status_code == 416
    listing = (await authorized.get("/api/v1/sources?q=运动")).json()
    assert listing["total"] == 1 and listing["items"][0]["id"] == item["id"]


async def test_foreign_source_upload_and_media_not_accessible(authorized, db, settings, tmp_path):
    item, up, data, done = await upload(authorized, settings, tmp_path)
    async with db.session() as s:
        s.add(User(username="another", password_hash=hash_password("another-test-password")))
    await authorized.post(
        "/api/v1/auth/login", json={"username": "another", "password": "another-test-password"}
    )
    authorized.headers["X-CSRF-Token"] = authorized.cookies["clipper_csrf"]
    assert (await authorized.get(f"/api/v1/sources/{item['id']}")).status_code == 404
    assert (await authorized.get(f"/api/v1/sources/{item['id']}/media")).status_code == 404
    assert (await authorized.put(f"/api/v1/uploads/{up['id']}/parts/0", content=data)).status_code == 404
    assert (await authorized.get("/api/v1/sources")).json()["total"] == 0


async def test_invalid_paths_size_and_unsealed_media(authorized):
    assert (
        await authorized.post(
            "/api/v1/sources", json={"name": "x", "mode": "uploaded", "filename": "../secret.mp4"}
        )
    ).status_code == 422
    assert (
        await authorized.post(
            "/api/v1/sources",
            json={"name": "x", "mode": "uploaded", "filename": "x.mp4", "source_path": "/etc/passwd"},
        )
    ).status_code == 422
    item = await source(authorized)
    assert (await authorized.get(f"/api/v1/sources/{item['id']}/media")).status_code == 409
    big = await authorized.post(
        f"/api/v1/sources/{item['id']}/uploads", json={"size_bytes": 1024**3 + 1, "sha256": "a" * 64}
    )
    assert big.status_code == 413


async def test_mismatched_and_damaged_file_never_becomes_playable(authorized):
    item = await source(authorized)
    data = b"not an mp4"
    up = (
        await authorized.post(
            f"/api/v1/sources/{item['id']}/uploads",
            json={"size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()},
        )
    ).json()
    assert (await authorized.put(f"/api/v1/uploads/{up['id']}/parts/0", content=data)).status_code == 200
    assert (
        await authorized.put(f"/api/v1/uploads/{up['id']}/parts/0", content=b"X" * len(data))
    ).status_code == 409
    bad_hash = await authorized.post(f"/api/v1/uploads/{up['id']}/complete", json={"sha256": "0" * 64})
    assert bad_hash.status_code == 409
    damaged = await authorized.post(
        f"/api/v1/uploads/{up['id']}/complete", json={"sha256": hashlib.sha256(data).hexdigest()}
    )
    assert damaged.status_code == 422
    assert (await authorized.get(f"/api/v1/sources/{item['id']}/media")).status_code == 409


async def test_local_source_never_advertises_server_media(authorized):
    item = await source(authorized, mode="local", sha256="a" * 64, size_bytes=50, duration_ms=18000)
    assert item["mode"] == "local" and item["verification"] == "client_reported"
    assert (await authorized.get(f"/api/v1/sources/{item['id']}/media")).status_code == 409
    assert (await authorized.get(f"/api/v1/sources/{uuid4()}")).status_code == 404


def test_source_store_rejects_escape(tmp_path):
    from app.features.sources.store import PrivateStore
    from app.contracts import DomainError
    import pytest

    with pytest.raises(DomainError):
        PrivateStore(tmp_path).path("../outside.mp4")


def test_private_store_writes_valid_long_windows_target_atomically(tmp_path):
    from app.features.sources.store import PrivateStore

    parent = tmp_path / ("x" * max(1, 210 - len(str(tmp_path))))
    store = PrivateStore(parent)
    key = "a" * 32 + ".mp3"
    store.write(key, b"real audio bytes")
    assert store.path(key).read_bytes() == b"real audio bytes"


async def test_source_service_ownership_is_required(db, settings, user):
    from app.features.sources.service import SourceService
    from app.contracts import DomainError
    import pytest

    with pytest.raises(DomainError) as err:
        await SourceService(db, settings).get(Actor(user.id), uuid4())
    assert err.value.status == 404


async def test_empty_parts_limits_and_resume(authorized, settings, tmp_path, monkeypatch):
    item = await source(authorized)
    zero = await authorized.post(
        f"/api/v1/sources/{item['id']}/uploads", json={"size_bytes": 0, "sha256": "a" * 64}
    )
    assert zero.status_code == 422
    data = video(tmp_path / "resume.mp4", settings)
    body = {"size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    endpoint = f"/api/v1/sources/{item['id']}/uploads"
    up = (await authorized.post(endpoint, json=body)).json()
    assert (
        await authorized.put(f"/api/v1/uploads/{up['id']}/parts/0", content=data + b"oversize")
    ).status_code == 413
    assert (await authorized.put(f"/api/v1/uploads/{up['id']}/parts/0", content=data)).status_code == 200
    resumed = (await authorized.post(endpoint, json=body)).json()
    assert resumed["id"] == up["id"] and len(resumed["received"]) == 1
    from app.features.sources import service

    actual = service.probe

    async def too_long(*args, **kwargs):
        result = await actual(*args, **kwargs)
        result["duration_ms"] = 30 * 60 * 1000 + 1
        return result

    monkeypatch.setattr(service, "probe", too_long)
    assert (
        await authorized.post(f"/api/v1/uploads/{up['id']}/complete", json={"sha256": body["sha256"]})
    ).status_code == 413


async def test_forged_playlist_cannot_request_external_media(authorized):
    item = await source(authorized)
    data = b"#EXTM3U\n#EXTINF:2,\nhttps://example.invalid/private.ts\n"
    digest = hashlib.sha256(data).hexdigest()
    up = (
        await authorized.post(
            f"/api/v1/sources/{item['id']}/uploads", json={"size_bytes": len(data), "sha256": digest}
        )
    ).json()
    await authorized.put(
        f"/api/v1/uploads/{up['id']}/parts/0", content=data, headers={"Content-Type": "video/mp4"}
    )
    assert (
        await authorized.post(f"/api/v1/uploads/{up['id']}/complete", json={"sha256": digest})
    ).status_code == 422
