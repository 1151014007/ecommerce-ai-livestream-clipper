"""Bounded exact transcoding. Native paths and options are generated internally."""

import asyncio
import hashlib
import math
import os
from pathlib import Path
import shutil
import tempfile
import time
from app.contracts import DomainError
from app.media.cover import caption_cover, configured_font
from app.media.probe import DEMUXERS, probe
from app.media.subtitles import ass, subtitles

MAX_VIDEO = 64 * 1024**2


async def render_cover_media(path, doc, info, output_dir, cfg, *, cancel_check=None):
    path = Path(path).resolve()
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise DomainError(409, "artifact_exists", "产物目录已存在")
    if not doc["range"]["start_ms"] <= doc["cover_ms"] < doc["range"]["end_ms"] <= info["duration_ms"]:
        raise DomainError(422, "cover_range", "封面时间超出片段范围")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".stage-", dir=output_dir.parent) as temp:
        stage = Path(temp)
        encoder = Encoder(cfg, stage, cancel_check)
        filters, width, height = crop_geometry(info, doc)
        await encoder.run(
            [
                "-protocol_whitelist",
                "file,pipe",
                "-ss",
                f"{doc['cover_ms'] / 1000:.3f}",
                "-f",
                DEMUXERS[path.suffix[1:].lower()],
                "-i",
                str(path),
                "-map_metadata",
                "-1",
                "-vf",
                filters,
                "-frames:v",
                "1",
                "-threads",
                "1",
                "cover.png",
            ]
        )
        await asyncio.to_thread(caption_cover, stage / "cover.png", doc.get("cover_text", ""), cfg)
        from PIL import Image

        with Image.open(stage / "cover.png") as image:
            image.verify()
        facts = await asyncio.to_thread(hashes, stage, ["cover.png"])
        await encoder.check()
        publish = stage / "published"
        publish.mkdir()
        os.replace(stage / "cover.png", publish / "cover.png")
        os.rename(publish, output_dir)
        return {
            "files": facts,
            "verification": "server_decoded",
            "media": {"kind": "image", "width": width, "height": height},
            "frame_source_ms": doc["cover_ms"],
        }


def crop_geometry(info, doc):
    w, h = int(info["width"]), int(info["height"])
    ratio = doc["ratio"]
    center = doc["crop_center"]
    if w < 2 or h < 2 or w > 16384 or h > 16384:
        raise DomainError(422, "dimensions_unsupported", "视频尺寸超出处理范围")
    if ratio == "original":
        cw, ch = w // 2 * 2, h // 2 * 2
        factor = min(1, 1280 / cw, 720 / ch)
        ow = max(2, math.floor(cw * factor / 2) * 2)
        oh = max(2, math.floor(ch * factor / 2) * 2)
    else:
        a, b = map(int, ratio.split(":"))
        r = a / b
        cw = math.floor(min(w, h * r) / 2) * 2
        ch = math.floor(min(h, w / r) / 2) * 2
        unit = math.floor(min(cw / a, ch / b, 1280 / a, 720 / b) / 2) * 2
        if unit < 2:
            raise DomainError(422, "dimensions_unsupported", "原片尺寸过小")
        ow, oh = a * unit, b * unit
    x = max(0, min(w - cw, round((w * center["x"] - cw / 2) / 2) * 2))
    y = max(0, min(h - ch, round((h * center["y"] - ch / 2) / 2) * 2))
    return f"crop={cw}:{ch}:{x}:{y},scale={ow}:{oh}:flags=lanczos,setsar=1,fps=30", ow, oh


class Encoder:
    def __init__(self, cfg, cwd, cancel_check):
        self.cfg, self.cwd, self.cancel_check = cfg, cwd, cancel_check
        self.deadline = time.monotonic() + min(300, cfg.video_render_timeout_seconds)

    async def check(self):
        if self.cancel_check:
            await self.cancel_check()
        if time.monotonic() >= self.deadline:
            raise DomainError(504, "render_timeout", "视频处理超时，未发布产物")

    async def run(self, args):
        await self.check()
        process = await asyncio.create_subprocess_exec(
            self.cfg.ffmpeg_bin,
            "-v",
            "error",
            "-nostdin",
            "-y",
            "-filter_threads",
            "1",
            *args,
            cwd=self.cwd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        waiter = asyncio.create_task(process.wait())
        try:
            while process.returncode is None:
                try:
                    await asyncio.wait_for(asyncio.shield(waiter), 0.25)
                except TimeoutError:
                    await self.check()
            if process.returncode:
                raise DomainError(422, "render_failed", "视频处理失败，请检查媒体和字体配置")
            await self.check()
        except BaseException:
            if process.returncode is None:
                process.kill()
                await process.wait()
            raise
        finally:
            await waiter


def hashes(directory, names):
    files = {}
    for name in names:
        path = directory / name
        size = path.stat().st_size
        if size == 0 or size > (MAX_VIDEO if name == "video.mp4" else 8 * 1024**2):
            raise DomainError(413, "artifact_size_limit", "产物超过大小限制")
        h = hashlib.sha256()
        with path.open("rb") as file:
            while data := file.read(1024**2):
                h.update(data)
        files[name] = {"sha256": h.hexdigest(), "size_bytes": size}
    return files


async def render_media(path, doc, info, output_dir, cfg, *, cancel_check=None):
    path = Path(path).resolve()
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise DomainError(409, "artifact_exists", "产物目录已存在，禁止覆盖")
    start, end = doc["range"]["start_ms"], doc["range"]["end_ms"]
    duration = end - start
    if not 0 <= start < end <= info["duration_ms"] or duration > 60000 or not start <= doc["cover_ms"] < end:
        raise DomainError(422, "render_range", "视频处理范围无效")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".stage-", dir=output_dir.parent) as temp:
        stage = Path(temp)
        encoder = Encoder(cfg, stage, cancel_check)
        await encoder.check()
        srt, vtt = subtitles(doc)
        (stage / "subtitles.srt").write_text(srt, encoding="utf-8")
        (stage / "subtitles.vtt").write_text(vtt, encoding="utf-8")
        filters, width, height = crop_geometry(info, doc)
        if doc.get("burn_subtitles", True) and doc["cues"]:
            fonts = stage / "fonts"
            fonts.mkdir()
            family = configured_font(cfg, 16).getname()[0]
            if not family or any(char in family for char in ",\r\n"):
                raise DomainError(409, "font_invalid", "字体名称无法用于字幕样式")
            shutil.copyfile(cfg.chinese_font_path, fonts / ("font" + Path(cfg.chinese_font_path).suffix))
            (stage / "captions.ass").write_text(ass(doc, width, height, family), encoding="utf-8")
            filters += ",subtitles=filename=captions.ass:fontsdir=fonts"
        extension = path.suffix.lower().lstrip(".")
        args = [
            "-protocol_whitelist",
            "file,pipe",
            "-ss",
            f"{start / 1000:.3f}",
            "-f",
            DEMUXERS[extension],
            "-i",
            str(path),
            "-t",
            f"{duration / 1000:.3f}",
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-map_metadata",
            "-1",
            "-sn",
            "-dn",
            "-vf",
            filters,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "22",
            "-maxrate",
            "4M",
            "-bufsize",
            "8M",
            "-pix_fmt",
            "yuv420p",
            "-threads",
            "2",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-af",
            "aresample=async=1:first_pts=0",
            "-fs",
            str(MAX_VIDEO),
            "-movflags",
            "+faststart",
            "video.mp4",
        ]
        await encoder.run(args)
        media = await probe(stage / "video.mp4", cfg)
        if (
            abs(media["duration_ms"] - duration) > 50
            or (media["width"], media["height"]) != (width, height)
            or media["video_codec"] != "h264"
            or bool(media["audio_codec"]) != bool(info["audio_codec"])
        ):
            raise DomainError(422, "render_verification_failed", "成片时长、尺寸或音轨校验失败，未发布产物")
        await encoder.run(
            [
                "-xerror",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                "video.mp4",
                "-map",
                "0:v:0",
                "-map",
                "0:a:0?",
                "-f",
                "null",
                "-",
            ]
        )
        frame_ms = max(0, min(doc["cover_ms"] - start, duration - 34))
        await encoder.run(
            [
                "-protocol_whitelist",
                "file,pipe",
                "-ss",
                f"{frame_ms / 1000:.3f}",
                "-i",
                "video.mp4",
                "-frames:v",
                "1",
                "-threads",
                "1",
                "cover.png",
            ]
        )
        await asyncio.to_thread(caption_cover, stage / "cover.png", doc.get("cover_text", ""), cfg)
        files = await asyncio.to_thread(
            hashes, stage, ["video.mp4", "cover.png", "subtitles.srt", "subtitles.vtt"]
        )
        await encoder.check()
        # Only verified files move out; support files are never public artifacts.
        publish = stage / "published"
        publish.mkdir()
        for name in files:
            os.replace(stage / name, publish / name)
        os.rename(publish, output_dir)
        return {
            "media": media,
            "files": files,
            "verification": "server_decoded",
            "encoding": "exact_h264_aac",
            "fps": 30,
        }
