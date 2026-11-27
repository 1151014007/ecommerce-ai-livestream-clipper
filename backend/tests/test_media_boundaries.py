import asyncio
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import pytest
from app.contracts import DomainError
from app.media.probe import probe
from tests.test_sources import source


async def test_silent_local_video_accepts_manual_clip_without_fabricated_transcript(authorized):
    local = await source(authorized, mode="local", sha256="a" * 64, size_bytes=1000, duration_ms=2000)
    response = await authorized.post(
        f"/api/v1/sources/{local['id']}/clips",
        json={
            "document": {
                "source_id": local["id"],
                "title": "手动选段",
                "range": {"start_ms": 0, "end_ms": 1000},
                "cover_ms": 100,
            }
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["document"]["cues"] == []
    saved = (await authorized.get(f"/api/v1/sources/{local['id']}")).json()
    assert saved["revision_id"] and saved["verification"] == "client_reported"
    assert saved["metadata"].get("audio_verified") is not True
    assert (await authorized.get(f"/api/v1/sources/{local['id']}/transcript")).status_code == 404
    pending = await source(authorized)
    denied = await authorized.post(
        f"/api/v1/sources/{pending['id']}/clips",
        json={
            "document": {
                "source_id": pending["id"],
                "title": "未上传",
                "range": {"start_ms": 0, "end_ms": 1000},
                "cover_ms": 100,
            }
        },
    )
    assert denied.status_code == 409


async def test_probe_uses_track_span_for_absolute_container_duration(monkeypatch):
    original = asyncio.create_subprocess_exec
    data = {
        "format": {"duration": "7.048", "start_time": "4.936"},
        "streams": [
            {
                "codec_type": "video",
                "codec_name": "h264",
                "start_time": "5.000",
                "duration": "2.048",
                "width": 320,
                "height": 180,
            },
            {"codec_type": "audio", "codec_name": "aac", "start_time": "4.936", "duration": "2.112"},
        ],
    }

    async def launch(*args, **kwargs):
        return await original(sys.executable, "-c", "print(" + repr(json.dumps(data)) + ")", **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)
    result = await probe(Path("offset.mp4"), SimpleNamespace(ffprobe_bin="unused"))
    assert result["duration_ms"] == 2112
    assert result["pts_start_seconds"] == "4.936"
    assert result["duration_basis"] == "track_span"


async def test_probe_kills_excessive_metadata_instead_of_buffering_it(monkeypatch):
    original = asyncio.create_subprocess_exec
    processes = []

    async def launch(*args, **kwargs):
        child = await original(
            sys.executable,
            "-c",
            "import sys,time;sys.stdout.buffer.write(b'x'*(3*1024*1024));sys.stdout.flush();time.sleep(20)",
            **kwargs,
        )
        processes.append(child)
        return child

    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)
    with pytest.raises(DomainError) as error:
        await asyncio.wait_for(probe(Path("oversized.mp4"), SimpleNamespace(ffprobe_bin="unused")), 5)
    assert error.value.code == "probe_output_too_large"
    assert processes[0].returncode is not None
