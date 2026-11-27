import hashlib
from io import BytesIO
import json
from uuid import UUID, uuid4
from zipfile import ZipFile
import pytest
from app.contracts import Actor, DomainError
from app.jobs.service import JobService
from app.jobs.worker import Worker
from tests.test_sources import upload
from tests.media_helpers import video
from tests.test_transcript_timeline import ready


async def package_fixture(client, db, cfg, user, tmp_path, with_product=False):
    from app.jobs.load import load_handlers

    source, _, _, _ = await upload(client, cfg, tmp_path)
    jobs = JobService(db, cfg)
    actor = Actor(user.id)
    worker = Worker(jobs, load_handlers(db, cfg))
    clips = []
    approvals = []
    transcript = product = None
    if with_product:
        transcript = (
            await client.put(
                f"/api/v1/sources/{source['id']}/transcript",
                json={
                    "expected_revision_id": None,
                    "segments": [
                        {"id": "one", "start_ms": 0, "end_ms": 900, "text": "商品包装"},
                        {"id": "two", "start_ms": 1000, "end_ms": 1900, "text": "商品机身"},
                    ],
                },
            )
        ).json()
        product = (
            await client.post(
                f"/api/v1/sources/{source['id']}/products",
                json={
                    "sku": "CAMERA-001",
                    "name": "运动相机",
                    "confirmed": True,
                    "segment_ids": ["one", "two"],
                    "expected_transcript_revision_id": transcript["id"],
                },
            )
        ).json()
    for index in range(2):
        doc = {
            "source_id": source["id"],
            "title": f"商品实拍 {index + 1}",
            "range": {"start_ms": index * 1000, "end_ms": index * 1000 + 900},
            "cover_ms": index * 1000 + 200,
            "copy": "商品实拍片段，保留原声。",
            "cues": [],
            "burn_subtitles": False,
        }
        if with_product:
            doc.update(
                transcript_revision_id=transcript["id"],
                product_id=product["id"],
                segment_ids=[["one", "two"][index]],
            )
        created = await client.post(f"/api/v1/sources/{source['id']}/clips", json={"document": doc})
        assert created.status_code == 200, created.text
        clip = created.json()
        quote = (
            await client.post(
                f"/api/v1/clips/{clip['id']}/render/quote", json={"expected_revision_id": clip["revision_id"]}
            )
        ).json()
        job = await jobs.submit(actor, quote["id"], f"render-package-{index}")
        await worker.run_once(UUID(job["id"]))
        result = await jobs.get(actor, job["id"])
        assert result["state"] == "succeeded", result
        inspection = (await client.get(f"/api/v1/clips/{clip['id']}/export-review")).json()
        approval = await client.post(
            f"/api/v1/clips/{clip['id']}/approve",
            json={
                "review_digest": inspection["review_digest"],
                "expected_revision_id": clip["revision_id"],
                "artifact_id": result["result"]["artifact_id"],
                "reviewed_content": True,
                "reviewed_rights": True,
            },
        )
        assert approval.status_code == 200, approval.text
        clips.append(clip)
        approvals.append(approval.json())
    return source, clips, approvals, worker, jobs, actor


async def test_actual_two_clip_package_hashes_video_decode_idempotency_and_disabled_delivery(
    authorized, db, settings, user, tmp_path
):
    from app.features.exports.service import ExportService

    source, clips, approvals, worker, jobs, actor = await package_fixture(
        authorized, db, settings, user, tmp_path
    )
    quote = (
        await authorized.post("/api/v1/exports/quote", json={"approval_ids": [a["id"] for a in approvals]})
    ).json()
    assert quote["requests"] == 0
    job = await jobs.submit(actor, quote["id"], "two-clip-package")
    assert (await jobs.submit(actor, quote["id"], "two-clip-package"))["id"] == job["id"]
    await worker.run_once(UUID(job["id"]))
    final = await jobs.get(actor, job["id"])
    assert final["state"] == "succeeded", final
    export = await ExportService(db, settings).get(actor, UUID(final["result"]["export_id"]))
    response = await authorized.get(f"/api/v1/exports/{export['id']}/file")
    assert response.status_code == 200
    assert hashlib.sha256(response.content).hexdigest() == export["sha256"]
    listed = (await authorized.get("/api/v1/exports?q=not-a-package-title&limit=20")).json()
    assert listed["items"] == [] and listed["total"] == 0
    listed = (await authorized.get("/api/v1/exports?q=商品实拍&limit=20")).json()
    assert listed["total"] == 1
    with ZipFile(BytesIO(response.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["schema"] == "live-clip-package/v1" and len(manifest["completed"]) == 2
        for item in manifest["completed"]:
            assert item["approval_id"] in {a["id"] for a in approvals}
            assert item["verification"] == "server_decoded"
            for entry in item["files"]:
                data = archive.read(entry["path"])
                assert (
                    hashlib.sha256(data).hexdigest() == entry["sha256"] and len(data) == entry["size_bytes"]
                )
                if entry["path"].endswith("/video.mp4"):
                    path = tmp_path / (item["clip_id"] + ".mp4")
                    path.write_bytes(data)
                    import subprocess

                    subprocess.run(
                        [settings.ffmpeg_bin, "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-"],
                        check=True,
                        capture_output=True,
                        timeout=30,
                    )
    denied = await authorized.post(
        f"/api/v1/exports/{export['id']}/deliveries",
        json={"target": "material_center", "request_id": str(uuid4())},
    )
    assert denied.status_code == 409 and denied.json()["code"] == "delivery_not_configured"
    targets = (await authorized.get("/api/v1/delivery-targets")).json()
    assert targets["items"][0]["enabled"] is False
    with pytest.raises(DomainError) as foreign:
        await ExportService(db, settings).get(Actor(uuid4()), UUID(export["id"]))
    assert foreign.value.status == 404


async def test_old_approval_rights_and_missing_original_cannot_authorize_new_export(
    authorized, db, settings, user, tmp_path
):
    source, clips, approvals, worker, jobs, actor = await package_fixture(
        authorized, db, settings, user, tmp_path
    )
    clip = clips[0]
    doc = clip["document"]
    doc["title"] = "修订的新标题"
    await authorized.put(
        f"/api/v1/clips/{clip['id']}", json={"expected_revision_id": clip["revision_id"], "document": doc}
    )
    response = await authorized.post("/api/v1/exports/quote", json={"approval_ids": [approvals[0]["id"]]})
    assert response.status_code == 409
    info = (await authorized.get(f"/api/v1/sources/{source['id']}")).json()
    changed = await authorized.patch(
        f"/api/v1/sources/{source['id']}/rights",
        json={"expected_rights_version": info["rights_version"], "rights": {"status": "review_needed"}},
    )
    assert changed.status_code == 200, changed.text
    assert (
        await authorized.post("/api/v1/exports/quote", json={"approval_ids": [approvals[1]["id"]]})
    ).status_code == 409
    stale = await authorized.patch(
        f"/api/v1/sources/{source['id']}/rights",
        json={"expected_rights_version": info["rights_version"], "rights": {"status": "self_owned"}},
    )
    assert stale.status_code == 409
    info = changed.json()
    await authorized.patch(
        f"/api/v1/sources/{source['id']}/rights",
        json={"expected_rights_version": info["rights_version"], "rights": {"status": "self_owned"}},
    )
    from app.features.sources.service import SourceService

    path, _, _ = await SourceService(db, settings).media(actor, UUID(source["id"]))
    path.unlink()
    response = await authorized.post(
        f"/api/v1/clips/{clips[1]['id']}/approve",
        json={
            "review_digest": approvals[1]["review"]["review_digest"],
            "expected_revision_id": clips[1]["revision_id"],
            "artifact_id": approvals[1]["artifact_id"],
            "reviewed_content": True,
            "reviewed_rights": True,
        },
    )
    assert response.status_code == 409


async def test_package_partial_failure_keeps_only_preverified_success(
    authorized, db, settings, user, tmp_path
):
    from app.features.renders.service import RenderService
    from app.features.exports.service import ExportService

    _, clips, approvals, worker, jobs, actor = await package_fixture(authorized, db, settings, user, tmp_path)
    quote = (
        await authorized.post("/api/v1/exports/quote", json={"approval_ids": [a["id"] for a in approvals]})
    ).json()
    path, _ = await RenderService(db, settings).file(actor, UUID(approvals[1]["artifact_id"]), "video.mp4")
    path.unlink()
    job = await jobs.submit(actor, quote["id"], "partial-package")
    await worker.run_once(UUID(job["id"]))
    result = await jobs.get(actor, job["id"])
    assert result["state"] == "partial_failed", result
    export = await ExportService(db, settings).get(actor, UUID(result["result"]["export_id"]))
    assert (
        len(export["manifest"]["completed"]) == 1
        and export["manifest"]["failed"][0]["clip_id"] == clips[1]["id"]
    )
    data = (await authorized.get(f"/api/v1/exports/{export['id']}/file")).content
    with ZipFile(BytesIO(data)) as archive:
        assert not any(clips[1]["id"] in name for name in archive.namelist())


def test_archive_paths_and_including_headers_size_limit():
    from app.features.exports.manifest import safe_archive_path, LimitedZipSink

    with pytest.raises(DomainError):
        safe_archive_path("../secret.mp4")
    with pytest.raises(DomainError):
        safe_archive_path("C:/secret.mp4")
    out = BytesIO()
    sink = LimitedZipSink(out, 16)
    sink.write(b"1234567890123456")
    with pytest.raises(DomainError):
        sink.write(b"x")
    assert len(out.getvalue()) == 16


async def test_local_finished_video_is_uploaded_and_independently_decoded_as_a_new_artifact(
    authorized, db, settings, user, tmp_path
):
    from app.jobs.load import load_handlers

    source = await ready(authorized, settings)
    doc = {
        "source_id": source["id"],
        "title": "本机原声片段",
        "range": {"start_ms": 0, "end_ms": 2000},
        "cover_ms": 500,
        "burn_subtitles": False,
        "cues": [],
    }
    clip = (await authorized.post(f"/api/v1/sources/{source['id']}/clips", json={"document": doc})).json()
    data = video(tmp_path / "finished.mp4", settings)
    facts = {
        name: {"sha256": "b" * 64, "size_bytes": 20}
        for name in ("video.mp4", "cover.png", "subtitles.srt", "subtitles.vtt", "copy.md", "edit.json")
    }
    facts["video.mp4"] = {"sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}
    receipt = {
        "id": str(uuid4()),
        "clip_revision_id": clip["revision_id"],
        "revision_hash": clip["document_hash"],
        "source_sha256": source["sha256"],
        "encoding": "exact_h264_aac",
        "verification": "client_reported",
        "media": {
            "width": 320,
            "height": 180,
            "duration_ms": 2000,
            "video_codec": "h264",
            "audio_codec": "aac",
        },
        "files": facts,
    }
    assert (
        await authorized.post(f"/api/v1/clips/{clip['id']}/local-receipts", json=receipt)
    ).status_code == 200
    url = f"/api/v1/local-receipts/{receipt['id']}/video"
    assert (await authorized.put(url, content=data)).status_code == 200
    assert (await authorized.put(url, content=b"wrong bytes")).status_code == 409
    quote = await authorized.post(f"/api/v1/local-receipts/{receipt['id']}/verify/quote", json={})
    assert quote.status_code == 200, quote.text
    jobs = JobService(db, settings)
    actor = Actor(user.id)
    job = await jobs.submit(actor, quote.json()["id"], "verify-client-video")
    await Worker(jobs, load_handlers(db, settings)).run_once(UUID(job["id"]))
    result = await jobs.get(actor, job["id"])
    assert result["state"] == "succeeded", result
    artifact = (await authorized.get(f"/api/v1/artifacts/{result['result']['artifact_id']}")).json()
    assert (
        artifact["verification"] == "server_decoded" and artifact["source_verification"] == "client_reported"
    )
    original = (await authorized.get(f"/api/v1/clips/{clip['id']}/local-receipts")).json()["items"][0]
    assert original["verification"] == "client_reported"
    inspection = (await authorized.get(f"/api/v1/clips/{clip['id']}/export-review")).json()
    body = {
        "review_digest": inspection["review_digest"],
        "expected_revision_id": clip["revision_id"],
        "artifact_id": artifact["id"],
        "reviewed_content": True,
        "reviewed_rights": True,
    }
    assert (await authorized.post(f"/api/v1/clips/{clip['id']}/approve", json=body)).status_code == 409
    body["acknowledge_client_source"] = True
    assert (await authorized.post(f"/api/v1/clips/{clip['id']}/approve", json=body)).status_code == 200
