"""Offline boundaries only; synthetic media is never showcase footage."""

import asyncio
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
import tracemalloc
from app.core.config import ROOT, get_settings
from app.features.analysis.batching import make_batches
from app.features.transcripts.schemas import ManualTranscript
from app.media.probe import probe


async def main():
    cfg = get_settings()
    parent = ROOT / ".local/offline-boundaries"
    parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    with TemporaryDirectory(dir=parent) as directory:
        temp = Path(directory).resolve()
        assert temp.is_relative_to(parent.resolve())
        media = temp / "synthetic-120s.mp4"
        subprocess.run(
            [
                cfg.ffmpeg_bin,
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=gray:s=320x180:r=8:d=120",
                "-an",
                "-c:v",
                "libx264",
                "-threads",
                "1",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                str(media),
            ],
            check=True,
            capture_output=True,
            timeout=60,
        )
        info = await probe(media, cfg)
        assert abs(info["duration_ms"] - 120000) <= 125
        block = b"x" * (1024**2)
        bulk = temp / "bounded-read.test"
        with bulk.open("wb") as out:
            for _ in range(64):
                out.write(block)
        tracemalloc.start()
        digest = hashlib.sha256()
        maximum = total = 0
        with bulk.open("rb") as stream:
            while data := stream.read(1024**2):
                maximum = max(maximum, len(data))
                total += len(data)
                digest.update(data)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        assert total == 64 * 1024**2 and maximum == 1024**2 and peak < 4 * 1024**2
        segments = [
            {
                "id": str(i),
                "start_ms": i * 2160,
                "end_ms": (i + 1) * 2160,
                "text": "离线边界测试台词，不能用于真实案例展示。" * 3,
            }
            for i in range(10000)
        ]
        ManualTranscript(expected_revision_id=None, segments=segments)
        batches = make_batches(segments, [])
        owned = [sid for batch in batches for sid in batch["owned_ids"]]
        prompt_max = max(sum(len(m["content"]) for m in b["messages"]) for b in batches)
        assert owned == [s["id"] for s in segments] and prompt_max <= 12000
        report = {
            "synthetic_video_duration_ms": info["duration_ms"],
            "video_dimensions": [320, 180],
            "streamed_test_bytes": total,
            "maximum_read_bytes": maximum,
            "python_traced_read_peak_bytes": peak,
            "transcript_segments": 10000,
            "synthetic_timeline_ms": 21600000,
            "offline_batches": len(batches),
            "max_prompt_characters": prompt_max,
            "elapsed_seconds": round(time.monotonic() - started, 2),
            "new_model_calls": 0,
            "limitations": "6小时仅验证时间轴元数据、1万句与有界提示词分批；64MiB读取和120秒合成短媒体是离线边界检查。未执行8GiB原片、6小时全片解码/云转写或进程总峰值基准。",
        }
        (ROOT / "docs/evidence/offline-boundaries.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
        )
        print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
