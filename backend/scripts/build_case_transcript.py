"""Build the authorized case only from existing paid response checkpoints; zero new submissions."""

import asyncio
import json
from uuid import UUID
from sqlalchemy import func, select

from app.contracts import Actor, DomainError
from app.core.config import ROOT, get_settings
from app.core.db import Database
from app.features.sources.audio import AudioComplete, AudioService
from app.features.transcripts.service import TranscriptService
from app.jobs.load import load_handlers
from app.jobs.models import UsageCall
from app.jobs.service import JobService, TERMINAL
from app.jobs.worker import Worker
from app.models import User
from scripts.verify_cloud_case import CaseLedger


async def main():
    cfg = get_settings()
    db = Database(cfg.database_url)
    try:
        async with db.session() as session:
            user = await session.scalar(select(User).where(User.username == cfg.bootstrap_admin_username))
            if user is None:
                raise DomainError(409, "owner_missing", "需要先初始化账号")
            actor = Actor(user.id)
        with CaseLedger(ROOT / ".local/cloud-case/case.json") as ledger:
            if any(
                ledger.data.get("entries", {}).get(f"asr-{i}", {}).get("state") != "succeeded" for i in (0, 1)
            ):
                raise DomainError(409, "case_incomplete", "先完成同一案例的两块 ASR；此脚本不发起新模型请求")
            sid = UUID(ledger.data["source_id"])
            sources = AudioService(db, cfg)
            source = await sources.get(actor, sid)
            await sources.seal(
                actor, sid, AudioComplete(expected_revision=source["revision"], last_sequence=1)
            )
            transcripts = TranscriptService(db, cfg)
            jobs = JobService(db, cfg)
            entry = ledger.data.setdefault("transcript", {})
            if not entry.get("quote_id"):
                quote = await transcripts.plan(actor, sid)
                if quote["requests"] != 0:
                    raise DomainError(409, "case_cache_miss", "缺少可复用响应，停止以避免新增调用")
                entry["quote_id"] = quote["id"]
                ledger.save()
            job = await jobs.submit(actor, entry["quote_id"], "showcase-v1:transcript")
            entry["job_id"] = job["id"]
            ledger.save()
            if job["state"] == "failed":
                job = await jobs.resume_checkpoints(actor, job["id"])
            if job["state"] not in TERMINAL:
                await Worker(jobs, load_handlers(db, cfg), "case-merge-only").run_once(UUID(job["id"]))
                job = await jobs.get(actor, job["id"])
            entry["state"] = job["state"]
            ledger.save()
            if job["state"] != "succeeded":
                raise DomainError(409, "case_merge_failed", "转写合并未完成，请检查阶段记录")
            result = await transcripts.get(actor, sid)
            async with db.session() as session:
                count = await session.scalar(select(func.count()).select_from(UsageCall))
            report = {
                "source_duration_ms": source["duration_ms"],
                "segments": len(result["segments"]),
                "words": sum(len(s["words"]) for s in result["segments"]),
                "timing_sources": sorted({s["timing_source"] for s in result["segments"]}),
                "first_speech_ms": result["segments"][0]["start_ms"] if result["segments"] else None,
                "last_speech_ms": result["segments"][-1]["end_ms"] if result["segments"] else None,
                "asr_submissions_total": count,
                "merge_new_submissions": 0,
                "state": job["state"],
                "note": "原始供应商词时间可追溯；无人工逐词金标准，不声明词边界误差为零。",
            }
            (ROOT / "docs/evidence/transcript-case.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(json.dumps(report, ensure_ascii=False))
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
