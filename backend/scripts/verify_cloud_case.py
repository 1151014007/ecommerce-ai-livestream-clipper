"""Dry-run by default. Fixed showcase slots: two ASR and one text submission in total."""

import argparse
import asyncio
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import subprocess
from uuid import UUID

from sqlalchemy import func, select

from app.contracts import Actor, DomainError
from app.core.config import ROOT, get_settings
from app.core.db import Database
from app.features.sources.models import AudioChunk
from app.features.sources.schemas import CompleteUpload, NewSource, NewUpload
from app.features.sources.service import SourceService
from app.jobs.service import Command, JobService, TERMINAL, digest
from app.jobs.models import UsageCall
from app.jobs.worker import Worker
from app.media.probe import probe
from app.models import User
from app.providers.aliyun.asr import Transcriber, normalize
from app.providers.aliyun.client import AliyunClient, ProviderError


class CaseLedger:
    def __init__(self, path):
        self.path = Path(path)

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = self.path.with_suffix(".lock").open("a+b")
        self.lock.seek(0, 2)
        if not self.lock.tell():
            self.lock.write(b"0")
            self.lock.flush()
        self.lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self.lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.lock.close()
            raise DomainError(409, "case_in_progress", "另一进程正在验证此案例") from None
        self.data = (
            json.loads(self.path.read_text(encoding="utf-8"))
            if self.path.exists()
            else {"version": 1, "entries": {}}
        )
        return self

    def __exit__(self, *args):
        self.lock.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(self.lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(self.lock.fileno(), fcntl.LOCK_UN)
        self.lock.close()

    def save(self):
        temp = self.path.with_suffix(".tmp")
        with temp.open("w", encoding="utf-8") as file:
            json.dump(self.data, file, ensure_ascii=False, indent=2)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, self.path)

    def slot(self, kind, index, input_hash):
        if kind not in {"asr", "text"} or index < 0 or index >= ({"asr": 2, "text": 1}[kind]):
            raise DomainError(409, "case_request_bound", "首个案例总共只允许两次 ASR 和一次文本请求")
        key = f"{kind}-{index}"
        previous = self.data["entries"].get(key)
        if previous and previous["input_hash"] != input_hash:
            raise DomainError(409, "case_input_changed", "案例槽位输入已变更，禁止用新内容重发旧请求")
        if previous is None:
            previous = {"input_hash": input_hash, "state": "planned"}
            self.data["entries"][key] = previous
            self.save()
        return previous


def sha256(path):
    value = hashlib.sha256()
    with path.open("rb") as file:
        while data := file.read(1024**2):
            value.update(data)
    return value.hexdigest()


def encode(cfg, source, target):
    subprocess.run(
        [
            cfg.ffmpeg_bin,
            "-v",
            "error",
            "-y",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            str(source),
            "-vf",
            "scale=w='min(1280,iw)':h=-2",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "22",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(target),
        ],
        check=True,
        capture_output=True,
        timeout=180,
    )


async def prepare_source(db, cfg, actor, ledger, args, info, file_hash):
    if ledger.data.get("source_hash") not in {None, file_hash}:
        raise DomainError(409, "case_input_changed", "首个案例已绑定其他原片")
    folder = ledger.path.parent
    if not ledger.data.get("source_id"):
        converted = folder / "source.mp4"
        await asyncio.to_thread(encode, cfg, args.video, converted)
        service = SourceService(db, cfg)
        item = await service.create(
            actor,
            NewSource(
                name="运动相机 · 公开开箱录像",
                mode="uploaded",
                filename="source.mp4",
                rights={
                    "status": "license_checked" if args.license else "review_needed",
                    "license": args.license,
                    "source_url": args.source_url,
                    "author": args.author,
                    "note": "公开许可开箱片段，非商业直播实绩",
                },
            ),
        )
        ledger.data.update(
            source_id=item["id"],
            source_hash=file_hash,
            source_duration_ms=info["duration_ms"],
            converted_sha256=await asyncio.to_thread(sha256, converted),
        )
        ledger.save()
    source_id = UUID(ledger.data["source_id"])
    service = SourceService(db, cfg)
    item = await service.get(actor, source_id)
    if not item["revision_id"]:
        converted = folder / "source.mp4"
        up = await service.init_upload(
            actor,
            source_id,
            NewUpload(size_bytes=converted.stat().st_size, sha256=ledger.data["converted_sha256"]),
        )
        for index in range(up["parts"]):
            with converted.open("rb") as file:
                file.seek(index * up["part_size"])
                data = file.read(up["part_size"])

            class Request:
                async def stream(self):
                    yield data

            await service.part(actor, UUID(up["id"]), index, Request())
        item = await service.complete(
            actor, UUID(up["id"]), CompleteUpload(sha256=ledger.data["converted_sha256"])
        )
    return item


async def verify(args):
    cfg = get_settings()
    if not args.video or not args.video.is_file():
        raise DomainError(422, "video_required", "请提供有权使用的本机视频路径 --video")
    info = await probe(args.video, cfg)
    if info["duration_ms"] > 90000 or not info["audio_codec"]:
        raise DomainError(422, "case_media_limit", "首个实测案例需要 90 秒以内且带原声的视频")
    original_hash = await asyncio.to_thread(sha256, args.video)
    if not args.execute:
        print(
            json.dumps(
                {
                    "mode": "dry_run",
                    "source_sha256": original_hash,
                    "duration_ms": info["duration_ms"],
                    "profile": cfg.aliyun_api_profile,
                    "model": cfg.asr_model,
                    "total_case_bounds": {"asr": 2, "text": 1},
                    "cloud_submissions": 0,
                },
                ensure_ascii=False,
            )
        )
        return
    if not cfg.dashscope_api_key.get_secret_value():
        raise DomainError(409, "provider_not_configured", "请在本机 .env 填写已有的阿里密钥")
    # Scoped to this process and one fixed job. The shared .env remains cloud-disabled.
    cfg = cfg.model_copy(
        update={
            "cloud_enabled": True,
            "cloud_bulk_enabled": False,
            "cloud_daily_limit_credits": Decimal(300),
            "cloud_max_reserved_credits_per_run": Decimal(100),
            "cloud_credit_reserve_per_call": Decimal(100),
        }
    )
    db = Database(cfg.database_url)
    try:
        async with db.session() as session:
            user = await session.scalar(select(User).where(User.username == cfg.bootstrap_admin_username))
            if user is None:
                raise DomainError(409, "owner_missing", "请先初始化本机账号")
            actor = Actor(user.id)
        with CaseLedger(ROOT / ".local/cloud-case/case.json") as ledger:
            item = await prepare_source(db, cfg, actor, ledger, args, info, original_hash)
            start = 0 if args.chunk == 0 else 59500
            end = min(start + 60000, info["duration_ms"])
            if end <= start:
                raise DomainError(422, "chunk_missing", "此视频不需要第二个音频块")
            audio = ledger.path.parent / f"audio-{args.chunk}.{args.format}"
            if not audio.exists():
                codec = (
                    ["-c:a", "libmp3lame", "-b:a", "64k"] if args.format == "mp3" else ["-c:a", "pcm_s16le"]
                )
                await asyncio.to_thread(
                    subprocess.run,
                    [
                        cfg.ffmpeg_bin,
                        "-v",
                        "error",
                        "-y",
                        "-ss",
                        str(start / 1000),
                        "-i",
                        str(ledger.path.parent / "source.mp4"),
                        "-t",
                        str((end - start) / 1000),
                        "-vn",
                        "-ar",
                        "16000",
                        "-ac",
                        "1",
                        *codec,
                        str(audio),
                    ],
                    check=True,
                    capture_output=True,
                    timeout=45,
                )
            audio_hash = await asyncio.to_thread(sha256, audio)
            entry = ledger.slot(
                "asr",
                args.chunk,
                digest(
                    {
                        "source": original_hash,
                        "audio": audio_hash,
                        "model": cfg.asr_model,
                        "profile": cfg.aliyun_api_profile,
                    }
                ),
            )
            if not entry.get("chunk_id"):
                audio_info = await probe(audio, cfg, audio_only=True)
                async with db.session() as session:
                    chunk = AudioChunk(
                        source_id=UUID(item["id"]),
                        owner_id=actor.user_id,
                        sequence=args.chunk,
                        media_start_ms=start,
                        media_end_ms=end,
                        storage_key=audio.relative_to(cfg.media_root).as_posix()
                        if audio.is_relative_to(cfg.media_root)
                        else f"case/{actor.user_id}/{audio.name}",
                        sha256=audio_hash,
                        size_bytes=audio.stat().st_size,
                        info=audio_info,
                    )
                    if not audio.is_relative_to(cfg.media_root):
                        from app.features.sources.store import PrivateStore

                        await asyncio.to_thread(
                            PrivateStore(cfg.media_root).write, chunk.storage_key, audio.read_bytes()
                        )
                    session.add(chunk)
                    await session.flush()
                    entry["chunk_id"] = str(chunk.id)
                ledger.save()
            service = JobService(db, cfg)
            if not entry.get("quote_id"):
                quote = await service.quote(
                    actor,
                    Command(
                        "transcribe",
                        UUID(item["id"]),
                        UUID(item["revision_id"]),
                        {"chunk_id": entry["chunk_id"], "early_timestamp_probe": True},
                        1,
                    ),
                )
                entry["quote_id"] = quote["id"]
                ledger.save()
            job = await service.submit(actor, entry["quote_id"], f"showcase-v1:asr-{args.chunk}")
            entry["job_id"] = job["id"]
            ledger.save()

            async def handle(ctx, command):
                from app.features.sources.store import PrivateStore

                async with db.session() as session:
                    chunk = await session.get(AudioChunk, UUID(command["payload"]["chunk_id"]))
                path = PrivateStore(cfg.media_root).path(chunk.storage_key)
                async with AliyunClient(cfg) as client:

                    async def send(request_key):
                        return await Transcriber(client).transcribe(
                            path.read_bytes(), args.format, request_key
                        )

                    raw = await ctx.external(
                        f"asr:{chunk.id}", digest({"audio": chunk.sha256, "model": cfg.asr_model}), send
                    )
                try:
                    result = normalize(
                        raw,
                        chunk.media_end_ms - chunk.media_start_ms,
                        encoded_duration_ms=chunk.info["duration_ms"],
                    )
                except ProviderError as error:
                    raise DomainError(422, error.code, str(error)) from None
                (ledger.path.parent / f"normalized-{args.chunk}.json").write_text(
                    json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                return {
                    "chunk_id": str(chunk.id),
                    "timing_level": result["timing_level"],
                    "text_characters": len(result["text"]),
                    "spans": len(result["spans"]),
                    "boundary_adjustments": len(result["boundary_adjustments"]),
                }

            if job["state"] == "failed":
                job = await service.resume_checkpoints(actor, job["id"])
            if job["state"] not in TERMINAL:
                await Worker(service, {"transcribe": handle}, "bounded-cloud-case").run_once(UUID(job["id"]))
                job = await service.get(actor, job["id"])
            entry.update(state=job["state"], result=job["result"])
            ledger.save()
            async with db.session() as session:
                submissions = await session.scalar(
                    select(func.count()).select_from(UsageCall).where(UsageCall.job_id == UUID(job["id"]))
                )
            report = {
                "profile": cfg.aliyun_api_profile,
                "model": cfg.asr_model,
                "state": job["state"],
                "verification": "cloud_verified" if job["state"] == "succeeded" else "not_verified",
                "timestamps_verified": job["result"].get("timing_level")
                in {"provider_word", "provider_segment"},
                "total_submissions_in_slot": submissions,
                "source_sha256": original_hash,
                "audio_sha256": audio_hash,
                "result": job["result"],
                "fixed_case_bounds": {"asr": 2, "text": 1},
                "paid_post_retries": 0,
                "credits_note": "内部预留，不代表供应商实际费用；未自动重发",
            }
            report_path = ROOT / "docs/evidence" / f"asr-{args.chunk}.json"
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps(report, ensure_ascii=False))
    finally:
        await db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path)
    parser.add_argument("--chunk", type=int, choices=[0, 1], default=0)
    parser.add_argument("--format", choices=["mp3", "wav"], default="mp3")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--source-url", default="")
    parser.add_argument("--author", default="")
    parser.add_argument("--license", default="")
    args = parser.parse_args()
    try:
        asyncio.run(verify(args))
    except DomainError as error:
        print(json.dumps({"code": error.code, "message": str(error)}, ensure_ascii=False))
        raise SystemExit(1) from None
    except Exception as error:
        print(
            json.dumps(
                {
                    "code": "verification_stopped",
                    "error_type": type(error).__name__,
                    "message": "验证已停止，请检查本机配置和阶段记录；未自动重发",
                },
                ensure_ascii=False,
            )
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
