"""One fixed text slot for the authorized case; dry-run unless --execute is supplied."""

import argparse
import asyncio
from decimal import Decimal
import json
from uuid import UUID

from sqlalchemy import func, select
from app.contracts import Actor, DomainError
from app.core.config import ROOT, get_settings
from app.core.db import Database
from app.features.analysis.batching import make_batches
from app.features.analysis.service import AnalysisService
from app.features.products.schemas import NewProduct
from app.features.products.service import ProductService
from app.features.transcripts.service import TranscriptService
from app.jobs.load import load_handlers
from app.jobs.models import UsageCall
from app.jobs.service import JobService, TERMINAL
from app.jobs.worker import Worker
from app.models import User
from scripts.verify_cloud_case import CaseLedger


async def main(execute):
    original = get_settings()
    db = Database(original.database_url)
    cfg = original.model_copy(
        update={
            "cloud_enabled": True,
            "cloud_bulk_enabled": False,
            "cloud_daily_limit_credits": Decimal(300),
            "cloud_max_reserved_credits_per_run": Decimal(100),
            "cloud_credit_reserve_per_call": Decimal(100),
        }
    )
    try:
        async with db.session() as session:
            user = await session.scalar(select(User).where(User.username == cfg.bootstrap_admin_username))
            if user is None:
                raise DomainError(409, "owner_missing", "请先初始化账号")
            actor = Actor(user.id)
        with CaseLedger(ROOT / ".local/cloud-case/case.json") as ledger:
            if ledger.data.get("transcript", {}).get("state") != "succeeded":
                raise DomainError(409, "transcript_not_ready", "请先合并同一案例的现有转写响应")
            source_id = UUID(ledger.data["source_id"])
            transcript = await TranscriptService(db, cfg).get(actor, source_id)
            products = ProductService(db, cfg)
            catalog = (await products.list(actor, source_id))["items"]
            if not execute:
                print(
                    json.dumps(
                        {
                            "mode": "dry_run",
                            "model": cfg.answer_model,
                            "transcript_segments": len(transcript["segments"]),
                            "batches": len(make_batches(transcript["segments"], catalog)),
                            "cloud_submissions": 0,
                            "remaining_case_text_slots": 0 if "text-0" in ledger.data["entries"] else 1,
                        },
                        ensure_ascii=False,
                    )
                )
                return
            existing = next((p for p in catalog if p["sku"] == "CAM-SJ4000"), None)
            if existing is None:
                existing = await products.save(
                    actor,
                    source_id,
                    NewProduct(
                        sku="CAM-SJ4000",
                        name="SJ4000 运动相机",
                        keywords=["SJ4000", "camera", "box"],
                        confirmed=False,
                    ),
                )
            ledger.data["product_id"] = existing["id"]
            ledger.save()
            service = AnalysisService(db, cfg)
            jobs = JobService(db, cfg)
            entry = ledger.data["entries"].get("text-0")
            if not entry or not entry.get("quote_id"):
                quote = await service.plan(actor, source_id)
                if quote["requests"] > 1:
                    raise DomainError(409, "case_text_bound", "此案例最多允许一次文本提交")
                entry = ledger.slot("text", 0, quote["input_hash"])
                entry.update(quote_id=quote["id"], model=cfg.answer_model, profile=cfg.aliyun_api_profile)
                ledger.save()
            job = await jobs.submit(actor, entry["quote_id"], "showcase-v1:text-0")
            entry["job_id"] = job["id"]
            ledger.save()
            existing_run = (
                await service.get(actor, UUID(job["result"]["analysis_run_id"]))
                if job["result"].get("analysis_run_id")
                else None
            )
            if job["state"] == "failed" and not (existing_run and existing_run["state"] == "reviewed"):
                job = await jobs.resume_checkpoints(actor, job["id"])
            if job["state"] not in TERMINAL:
                await Worker(jobs, load_handlers(db, cfg), "bounded-text-case").run_once(UUID(job["id"]))
                job = await jobs.get(actor, job["id"])
            entry["state"] = job["state"]
            ledger.save()
            run = (
                await service.get(actor, UUID(job["result"]["analysis_run_id"]))
                if job["result"].get("analysis_run_id")
                else None
            )
            async with db.session() as session:
                slot_count = await session.scalar(
                    select(func.count()).select_from(UsageCall).where(UsageCall.job_id == UUID(job["id"]))
                )
                case_ids = [UUID(e["job_id"]) for e in ledger.data["entries"].values() if e.get("job_id")]
                total = await session.scalar(
                    select(func.count()).select_from(UsageCall).where(UsageCall.job_id.in_(case_ids))
                )
                usage = await session.scalar(select(UsageCall).where(UsageCall.job_id == UUID(job["id"])))
                measured = {
                    k: v
                    for k, v in (usage.provider_usage if usage else {}).items()
                    if k
                    in {"prompt_tokens", "completion_tokens", "input_tokens", "output_tokens", "total_tokens"}
                    and type(v) in {int, float}
                }
            report = {
                "review_state": run["state"] if run else None,
                "model": entry["model"],
                "profile": entry["profile"],
                "state": job["state"],
                "text_submissions_in_slot": slot_count,
                "all_case_submissions": total,
                "provider_token_usage": measured,
                "candidates": len(run["candidates"]) if run else 0,
                "review_flags": sorted({flag for c in run["candidates"] for flag in c["review_flags"]})
                if run
                else [],
                "note": "推荐来自同一真实录像台词；商品建议需要人工确认。内部额度不代表实际账单。",
            }
            (ROOT / "docs/evidence/analysis-case.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(json.dumps(report, ensure_ascii=False))
    finally:
        await db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    asyncio.run(main(parser.parse_args().execute))
