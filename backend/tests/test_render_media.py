import asyncio
from array import array
import hashlib
from pathlib import Path
import subprocess
from uuid import UUID, uuid4
import pytest
from app.contracts import Actor, DomainError
from app.media.probe import probe
from tests.test_sources import source, upload


def markers(path, cfg, *, offset=False, vfr=False, audio=True):
    args = [
        cfg.ffmpeg_bin,
        "-v",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=red:s=320x240:r=30:d=4,drawbox=x=0:y=0:w=iw:h=ih:color=blue:t=fill:enable='gte(t,1)'",
    ]
    if audio:
        args += ["-f", "lavfi", "-i", "aevalsrc='if(between(t,1.3,1.38),0.8*sin(2*PI*1000*t),0)':s=48000:d=4"]
    if vfr:
        args += ["-vf", "select='if(lt(t,1),not(mod(n,2)),1)'", "-fps_mode", "vfr"]
    args += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    if audio:
        args += ["-c:a", "aac"]
    if offset:
        args += ["-output_ts_offset", "4.936"]
    subprocess.run([*args, str(path)], check=True, capture_output=True, timeout=20)


def document(ratio="original", burn=False):
    return {
        "title": "相机标记测试",
        "source_id": str(uuid4()),
        "range": {"start_ms": 800, "end_ms": 2200},
        "ratio": ratio,
        "crop_center": {"x": 0.5, "y": 0.5},
        "cover_ms": 1300,
        "cover_text": "真实画面",
        "burn_subtitles": burn,
        "cues": [{"id": "a", "start_ms": 850, "end_ms": 1900, "text": "中文第一行\r\n第二行"}],
    }


@pytest.mark.parametrize(
    "offset,vfr,audio",
    [(False, False, True), (True, False, True), (False, True, True), (False, False, False)],
)
async def test_actual_cut_has_frame_and_audio_accuracy_with_vfr_nonzero_pts_and_silent_video(
    settings, tmp_path, offset, vfr, audio
):
    from app.media.ffmpeg import render_media

    path = tmp_path / "input.mp4"
    markers(path, settings, offset=offset, vfr=vfr, audio=audio)
    info = await probe(path, settings)
    out = tmp_path / "render"
    result = await render_media(path, document(), info, out, settings)
    assert result["verification"] == "server_decoded" and abs(result["media"]["duration_ms"] - 1400) <= 50
    frames = subprocess.run(
        [
            settings.ffmpeg_bin,
            "-v",
            "error",
            "-i",
            str(out / "video.mp4"),
            "-vf",
            "scale=1:1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ],
        check=True,
        capture_output=True,
        timeout=20,
    ).stdout
    blue = next(i for i in range(len(frames) // 3) if frames[i * 3 + 2] > frames[i * 3])
    assert abs(blue / 30 - 0.2) <= 1 / 30 + 0.002
    assert bool(result["media"]["audio_codec"]) == audio
    if audio:
        pcm = subprocess.run(
            [
                settings.ffmpeg_bin,
                "-v",
                "error",
                "-i",
                str(out / "video.mp4"),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "48000",
                "-f",
                "s16le",
                "-",
            ],
            check=True,
            capture_output=True,
            timeout=20,
        ).stdout
        samples = array("h")
        samples.frombytes(pcm)
        onset = (
            next(
                i
                for i in range(len(samples) // 240)
                if max(abs(x) for x in samples[i * 240 : (i + 1) * 240]) > 5000
            )
            * 0.005
        )
        assert abs(onset - 0.5) <= 0.05
    assert "00:00:00,050 --> 00:00:01,100" in (out / "subtitles.srt").read_text(encoding="utf8")
    for name, entry in result["files"].items():
        data = (out / name).read_bytes()
        assert entry["sha256"] == hashlib.sha256(data).hexdigest()


@pytest.mark.parametrize("ratio,expected", [("1:1", (240, 240)), ("3:4", (180, 240)), ("9:16", (126, 224))])
async def test_real_crop_burns_crlf_chinese_subtitles(settings, tmp_path, ratio, expected):
    from app.media.ffmpeg import render_media

    path = tmp_path / "input.mp4"
    markers(path, settings)
    result = await render_media(
        path, document(ratio, True), await probe(path, settings), tmp_path / "out", settings
    )
    assert (result["media"]["width"], result["media"]["height"]) == expected
    assert (tmp_path / "out/cover.png").read_bytes().startswith(b"\x89PNG")
    assert (tmp_path / "out/subtitles.vtt").read_text(encoding="utf8").startswith("WEBVTT\n")
    frame = subprocess.run(
        [
            settings.ffmpeg_bin,
            "-v",
            "error",
            "-ss",
            "0.5",
            "-i",
            str(tmp_path / "out/video.mp4"),
            "-frames:v",
            "1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ],
        check=True,
        capture_output=True,
        timeout=20,
    ).stdout
    assert sum(1 for i in range(0, len(frame), 3) if min(frame[i : i + 3]) > 180) > 8


async def test_invalid_configured_font_does_not_publish_silently_missing_subtitles(settings, tmp_path):
    from app.media.ffmpeg import render_media
    path = tmp_path / "input.mp4"
    markers(path, settings)
    font = tmp_path / "invalid.otf"
    font.write_bytes(b"not an actual font")
    cfg = settings.model_copy(update={"chinese_font_path": str(font)})
    doc = document(burn=True)
    doc["cover_text"] = ""
    with pytest.raises(DomainError) as error:
        await render_media(path, doc, await probe(path, cfg), tmp_path / "output", cfg)
    assert error.value.code == "font_invalid"
    assert not (tmp_path / "output").exists()


async def test_cancel_timeout_disk_failure_never_publish_or_overwrite(settings, tmp_path, monkeypatch):
    from app.media.ffmpeg import render_media

    path = tmp_path / "input.mp4"
    markers(path, settings)
    info = await probe(path, settings)

    async def cancelled():
        raise DomainError(409, "cancelled", "cancelled")

    with pytest.raises(DomainError, match="cancelled"):
        await render_media(path, document(), info, tmp_path / "cancelled", settings, cancel_check=cancelled)
    assert not (tmp_path / "cancelled").exists()
    fast = settings.model_copy(update={"video_render_timeout_seconds": 0})
    with pytest.raises(DomainError):
        await render_media(path, document(), info, tmp_path / "timeout", fast)
    assert not (tmp_path / "timeout").exists()
    out = tmp_path / "good"
    await render_media(path, document(), info, out, settings)
    previous = (out / "video.mp4").read_bytes()
    with pytest.raises(DomainError):
        await render_media(path, document(), info, out, settings)
    assert (out / "video.mp4").read_bytes() == previous
    original = Path.write_text

    def failed(self, *args, **kwargs):
        if self.name == "subtitles.srt":
            raise OSError("disk full")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", failed)
    with pytest.raises(OSError):
        await render_media(path, document(), info, tmp_path / "disk", settings)
    assert not (tmp_path / "disk").exists() and not list(tmp_path.glob(".stage-*"))


async def test_owned_uploaded_render_job_range_and_stale_quote(authorized, db, settings, user, tmp_path):
    from app.features.renders.service import RenderService
    from app.jobs.service import JobService
    from app.jobs.load import load_handlers
    from app.jobs.worker import Worker

    item, _, _, done = await upload(authorized, settings, tmp_path)
    doc = document()
    doc["source_id"] = item["id"]
    doc["range"] = {"start_ms": 200, "end_ms": 1500}
    doc["cover_ms"] = 500
    clip = (await authorized.post(f"/api/v1/sources/{item['id']}/clips", json={"document": doc})).json()
    url = f"/api/v1/clips/{clip['id']}/render/quote"
    quote = (await authorized.post(url, json={"expected_revision_id": clip["revision_id"]})).json()
    assert quote["requests"] == 0
    jobs = JobService(db, settings)
    actor = Actor(user.id)
    job = await jobs.submit(actor, quote["id"], "actual-render")
    await Worker(jobs, load_handlers(db, settings)).run_once(UUID(job["id"]))
    final = await jobs.get(actor, job["id"])
    assert final["state"] == "succeeded", final
    artifact = await RenderService(db, settings).get(actor, UUID(final["result"]["artifact_id"]))
    assert artifact["verification"] == "server_decoded"
    url = f"/api/v1/artifacts/{artifact['id']}/files/video.mp4"
    response = await authorized.get(url, headers={"Range": "bytes=0-15"})
    assert response.status_code == 206 and len(response.content) == 16
    from app.features.clips.service import ClipService
    from app.features.clips.schemas import ClipDocument

    stale = await authorized.post(
        f"/api/v1/clips/{clip['id']}/render/quote", json={"expected_revision_id": clip["revision_id"]}
    )
    await ClipService(db, settings).save(
        actor,
        UUID(item["id"]),
        ClipDocument.model_validate(clip["document"]),
        UUID(clip["id"]),
        UUID(clip["revision_id"]),
    )
    with pytest.raises(DomainError) as conflict:
        await jobs.submit(actor, stale.json()["id"], "stale-render")
    assert conflict.value.status == 409
    with pytest.raises(DomainError) as denied:
        await RenderService(db, settings).get(Actor(uuid4()), UUID(artifact["id"]))
    assert denied.value.status == 404
    local = await source(authorized, mode="local", duration_ms=3000, size_bytes=50, sha256="a" * 64)
    with pytest.raises(DomainError) as missing:
        await RenderService(db, settings).plan_preview(actor, UUID(local["id"]), 0)
    assert missing.value.code == "needs_local_file"


async def test_running_encoder_is_killed_on_cancellation_and_timeout(settings, tmp_path, monkeypatch):
    from app.media.ffmpeg import Encoder

    processes = []
    original = asyncio.create_subprocess_exec

    async def spawn(*args, **kwargs):
        process = await original(*args, **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    count = 0

    async def cancel():
        nonlocal count
        count += 1
        if count >= 2:
            raise DomainError(409, "cancelled", "cancelled")

    args = ["-re", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30", "-f", "null", "-"]
    with pytest.raises(DomainError, match="cancelled"):
        await Encoder(settings, tmp_path, cancel).run(args)
    assert processes[-1].returncode is not None
    with pytest.raises(DomainError) as timeout:
        await Encoder(settings.model_copy(update={"video_render_timeout_seconds": 0.1}), tmp_path, None).run(
            args
        )
    assert timeout.value.code == "render_timeout" and processes[-1].returncode is not None


@pytest.mark.parametrize("cancel", [False, True])
async def test_edit_or_cancel_during_real_render_never_publishes_as_current(
    authorized, db, settings, user, tmp_path, monkeypatch, cancel
):
    import app.features.renders.service as module
    from app.features.clips.service import ClipService
    from app.features.clips.schemas import ClipDocument
    from app.jobs.service import JobService
    from app.jobs.worker import Worker
    from app.jobs.load import load_handlers
    from app.features.renders.models import RenderArtifact
    from sqlalchemy import select, func

    item, _, _, _ = await upload(authorized, settings, tmp_path)
    doc = document()
    doc["source_id"] = item["id"]
    doc["range"] = {"start_ms": 200, "end_ms": 1500}
    doc["cover_ms"] = 500
    response = await authorized.post(f"/api/v1/sources/{item['id']}/clips", json={"document": doc})
    assert response.status_code == 200, response.text
    clip = response.json()
    actor = Actor(user.id)
    jobs = JobService(db, settings)
    quote = await module.RenderService(db, settings).plan(actor, UUID(clip["id"]), UUID(clip["revision_id"]))
    job = await jobs.submit(actor, quote["id"], "late-render")
    original = module.render_media

    async def delayed(*args, **kwargs):
        result = await original(*args, **kwargs)
        if cancel:
            await jobs.cancel(actor, job["id"])
        else:
            changed = ClipDocument.model_validate(clip["document"])
            changed.title = "后来的改稿"
            await ClipService(db, settings).save(
                actor, UUID(item["id"]), changed, UUID(clip["id"]), UUID(clip["revision_id"])
            )
        return result

    monkeypatch.setattr(module, "render_media", delayed)
    await Worker(jobs, load_handlers(db, settings)).run_once(UUID(job["id"]))
    result = await jobs.get(actor, job["id"])
    current = await ClipService(db, settings).get(actor, UUID(clip["id"]))
    assert current["active_render_id"] is None
    if cancel:
        assert result["state"] == "cancelled"
        async with db.session() as session:
            assert await session.scalar(select(func.count()).select_from(RenderArtifact)) == 0
        assert not list(settings.media_root.glob("artifacts/*/*"))
    else:
        assert result["state"] == "succeeded" and result["result"]["adopted"] is False
        artifact = await module.RenderService(db, settings).get(actor, UUID(result["result"]["artifact_id"]))
        assert (
            artifact["clip_revision_id"] == clip["revision_id"]
            and artifact["document"]["title"] != "后来的改稿"
        )
