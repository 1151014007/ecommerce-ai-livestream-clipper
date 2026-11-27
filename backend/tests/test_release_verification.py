from zipfile import ZipFile
import pytest
from app.core.config import ROOT
from scripts.verify_release import scan_public_files, verify_package
from scripts.backup import snapshot_manifest, verify_snapshot, restore_snapshot


def test_public_scan_detects_actual_local_secret_without_echoing_it(tmp_path):
    secret = "private-value-for-test-only-0123456789"
    path = tmp_path / "notes.md"
    path.write_text("configuration=" + secret)
    with pytest.raises(ValueError) as error:
        scan_public_files([path], [secret])
    assert secret not in str(error.value)
    path.write_text("configuration is supplied locally")
    assert scan_public_files([path], [secret]) == 1


def test_real_example_integrity_and_tampered_file_are_checked(tmp_path):
    example = ROOT / "examples/sj4000-reviewed-clips.zip"
    result = verify_package(example)
    assert result["completed"] == 2 and result["files"] == 12
    broken = tmp_path / "broken.zip"
    with ZipFile(example) as original, ZipFile(broken, "w") as out:
        for name in original.namelist():
            data = original.read(name)
            if name.endswith("subtitles.srt"):
                data += b"tampered"
            out.writestr(name, data)
    with pytest.raises(ValueError):
        verify_package(broken)


def test_snapshot_tamper_and_business_database_are_rejected_before_restore(tmp_path, monkeypatch):
    from scripts import backup

    folder = tmp_path / "snapshot"
    folder.mkdir()
    (folder / "database.dump").write_bytes(b"fixture-dump-not-a-real-database")
    (folder / "media").mkdir()
    (folder / "media" / "safe.mp4").write_bytes(b"fixture")
    snapshot_manifest(folder, "live-clipper-release-db-1", "live_clipper")
    assert verify_snapshot(folder)["files"]
    external = []
    monkeypatch.setattr(backup, "docker_run", lambda *a, **k: external.append(a))
    with pytest.raises(ValueError):
        restore_snapshot(folder, "live-clipper-release-db-1", "business", tmp_path / "restored")
    assert not external
    (folder / "media" / "safe.mp4").write_bytes(b"changed")
    with pytest.raises(ValueError):
        restore_snapshot(folder, "live-clipper-release-db-1", "restore_test", tmp_path / "restored")
    assert not external


def test_snapshot_does_not_restore_unlisted_media(tmp_path):
    (tmp_path / "database.dump").write_bytes(b"fixture")
    (tmp_path / "media").mkdir()
    snapshot_manifest(tmp_path, "live-clipper-release-db-1", "live_clipper")
    (tmp_path / "media" / "unlisted.txt").write_text("unexpected content")
    with pytest.raises(ValueError):
        verify_snapshot(tmp_path)


def test_docker_config_preserves_existing_bytes(tmp_path):
    from scripts.configure_release import configure

    target = tmp_path / ".env"
    target.write_bytes(b"# retain this deployment configuration exactly\n")
    before = target.read_bytes()
    assert configure(target) is False
    assert target.read_bytes() == before


async def test_release_local_input_cap_is_consistent_and_rejected_before_media_work(authorized):
    response = await authorized.post(
        "/api/v1/sources",
        json={
            "name": "oversized",
            "mode": "local",
            "filename": "big.mp4",
            "sha256": "a" * 64,
            "size_bytes": 2 * 1024**3 + 1,
            "duration_ms": 1000,
        },
    )
    assert response.status_code == 422
    assert (await authorized.get("/api/v1/source-limits")).json()["local_max_bytes"] == 2 * 1024**3
    assert (await authorized.get("/api/v1/settings")).json()["local_video_max_gib"] == 2


async def test_private_media_range_and_isolation_headers_survive_release(authorized, settings, tmp_path):
    from tests.test_sources import upload

    item, _, data, _ = await upload(authorized, settings, tmp_path)
    response = await authorized.get(f"/api/v1/sources/{item['id']}/media", headers={"Range": "bytes=0-31"})
    assert response.status_code == 206 and response.content == data[:32]
    assert response.headers["cross-origin-opener-policy"] == "same-origin"
    assert response.headers["cross-origin-embedder-policy"] == "require-corp"
    assert response.headers["cache-control"] == "private, no-store"
