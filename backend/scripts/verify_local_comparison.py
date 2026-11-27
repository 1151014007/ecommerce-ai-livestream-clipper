"""Offline native/browser comparison of the authorized sample. No DB or provider calls."""

import asyncio
import hashlib
import json
from pathlib import Path
import subprocess
from uuid import uuid4
from app.core.config import ROOT, get_settings
from app.media.ffmpeg import render_media
from app.media.probe import probe


async def main():
    cfg = get_settings()
    source = ROOT / ".local/reference-media/sj4000-authorized-75s.mp4"
    browser = ROOT / ".local/e2e/local-output/video.mp4"
    report = json.loads((ROOT / "docs/evidence/browser-local-render.json").read_text(encoding="utf8"))
    if hashlib.sha256(source.read_bytes()).hexdigest() != report["source_sha256"]:
        raise RuntimeError("Authorized source hash changed")
    doc = {
        "source_id": str(uuid4()),
        "title": "This is the box.",
        "range": {"start_ms": 19160, "end_ms": 25000},
        "ratio": "9:16",
        "crop_center": {"x": 0.55, "y": 0.5},
        "cover_ms": 20000,
        "cover_text": "SJ4000 真实开箱",
        "burn_subtitles": True,
        "cues": [{"id": "a", "start_ms": 19160, "end_ms": 20360, "text": "This is the box.\n包装展示"}],
    }
    output = ROOT / ".local/evidence/native-comparison" / uuid4().hex
    native = await render_media(source, doc, await probe(source, cfg), output, cfg)
    browser_info = await probe(browser, cfg)

    def frame(path: Path):
        return subprocess.run(
            [
                cfg.ffmpeg_bin,
                "-v",
                "error",
                "-i",
                str(path),
                "-frames:v",
                "1",
                "-vf",
                "scale=32:32",
                "-pix_fmt",
                "rgb24",
                "-f",
                "rawvideo",
                "-",
            ],
            check=True,
            capture_output=True,
            timeout=30,
        ).stdout

    left, right = frame(browser), frame(output / "video.mp4")
    difference = sum(abs(a - b) for a, b in zip(left, right)) / len(left)
    delta = abs(native["media"]["duration_ms"] - browser_info["duration_ms"])
    assert delta <= 50 and difference <= 20
    evidence = {
        "source_sha256": report["source_sha256"],
        "range_ms": [19160, 25000],
        "native_duration_ms": native["media"]["duration_ms"],
        "browser_duration_ms": browser_info["duration_ms"],
        "duration_difference_ms": delta,
        "first_frame_32x32_mean_absolute_channel_difference": round(difference, 3),
        "dimensions": [native["media"]["width"], native["media"]["height"]],
        "browser_output_sha256": hashlib.sha256(browser.read_bytes()).hexdigest(),
        "native_output_sha256": native["files"]["video.mp4"]["sha256"],
        "new_model_calls": 0,
        "note": "同一真实片段、范围及裁切配方；编码器版本/预设不同，不要求字节相同。像素比较不代替逐帧时间基准。",
    }
    (ROOT / "docs/evidence/native-browser-comparison.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf8"
    )
    print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
