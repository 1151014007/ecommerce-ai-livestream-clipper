import asyncio
import json
import math
from pathlib import Path

from app.contracts import DomainError

DEMUXERS = {
    "mp4": "mov",
    "mov": "mov",
    "mkv": "matroska",
    "webm": "matroska",
    "mp3": "mp3",
    "wav": "wav",
    "m4a": "mov",
    "ogg": "ogg",
    "opus": "ogg",
}


async def probe(path: Path, cfg, *, extension: str | None = None, audio_only=False):
    demuxer = DEMUXERS.get(extension or path.suffix[1:].lower())
    if not demuxer:
        raise DomainError(422, "unsupported_media", "文件格式不支持")
    args = [
        cfg.ffprobe_bin,
        "-v",
        "error",
        "-protocol_whitelist",
        "file,pipe",
        "-f",
        demuxer,
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(path),
    ]
    process = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=30)
    except (TimeoutError, asyncio.CancelledError):
        process.kill()
        await process.wait()
        raise DomainError(422, "probe_timeout", "媒体校验超时") from None
    try:
        if process.returncode:
            raise ValueError()
        result = json.loads(stdout)
        duration = float(result["format"]["duration"])
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError()
        streams = result.get("streams", [])
        videos = [
            s
            for s in streams
            if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        ]
        audios = [s for s in streams if s.get("codec_type") == "audio"]
        if (not audio_only and not videos) or (audio_only and (not audios or videos)):
            raise ValueError()
        v = videos[0] if videos else {}
        a = audios[0] if audios else {}
        return {
            "duration_ms": round(duration * 1000),
            "width": v.get("width"),
            "height": v.get("height"),
            "video_codec": v.get("codec_name"),
            "audio_codec": a.get("codec_name"),
            "sample_rate": int(a.get("sample_rate", 0)),
            "channels": a.get("channels", 0),
            "fps": v.get("avg_frame_rate"),
            "pts_start_seconds": result["format"].get("start_time", "0"),
            "browser_playable": bool(
                v.get("codec_name") == "h264"
                and a.get("codec_name") in {None, "aac", "mp3"}
                and demuxer == "mov"
            ),
        }
    except (ValueError, KeyError, TypeError):
        raise DomainError(422, "invalid_media", "文件损坏，或实际媒体类型与扩展名不符") from None


async def decode_audio_duration(path, cfg, extension):
    process = await asyncio.create_subprocess_exec(
        cfg.ffmpeg_bin,
        "-v",
        "error",
        "-protocol_whitelist",
        "file,pipe",
        "-f",
        DEMUXERS[extension],
        "-i",
        str(path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-progress",
        "pipe:1",
        "-nostats",
        "-f",
        "null",
        "-",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), 30)
    except (TimeoutError, asyncio.CancelledError):
        process.kill()
        await process.wait()
        raise DomainError(422, "audio_decode_timeout", "音频解码校验超时") from None
    times = [
        int(line.split("=", 1)[1])
        for line in stdout.decode().splitlines()
        if line.startswith("out_time_us=") and line.split("=", 1)[1].lstrip("-").isdigit()
    ]
    if process.returncode or not times or max(times) <= 0:
        raise DomainError(422, "audio_decode_failed", "音频内容无法解码")
    return round(max(times) / 1000)
