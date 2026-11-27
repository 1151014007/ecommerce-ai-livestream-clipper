"""Record an operator's two explicit case decisions, without invoking any provider."""

import asyncio
import json
import re
from uuid import UUID
from sqlalchemy import func, select
from app.contracts import Actor, DomainError
from app.core.config import ROOT, get_settings
from app.core.db import Database
from app.features.analysis.review import ReviewDecision, ReviewService
from app.features.transcripts.service import TranscriptService
from app.jobs.models import Job, UsageCall
from app.models import User
from scripts.verify_cloud_case import CaseLedger


async def main():
    cfg = get_settings()
    db = Database(cfg.database_url)
    try:
        async with db.session() as session:
            user = await session.scalar(select(User).where(User.username == cfg.bootstrap_admin_username))
            actor = Actor(user.id)
        with CaseLedger(ROOT / ".local/cloud-case/case.json") as ledger:
            entry = ledger.data["entries"]["text-0"]
            async with db.session() as session:
                job = await session.get(Job, UUID(entry["job_id"]))
                run_id = UUID(job.result["analysis_run_id"])
            service = ReviewService(db, cfg)
            proposals = (await service.proposals(actor, run_id))["items"]
            transcript = await TranscriptService(db, cfg).get(actor, UUID(ledger.data["source_id"]))
            lookup = {s["id"]: s for s in transcript["segments"]}
            first = next(p for p in proposals if p["proposal_id"] == "0:0")
            excerpt = None
            for sid in first["segment_ids"]:
                match = re.search(r"This is the box[.!]?", lookup[sid]["text"], re.I)
                if match:
                    excerpt = match.group(0)
                    break
            if not excerpt:
                raise DomainError(409, "manual_case_review_required", "原话未命中预期摘录，不自动补造标题")
            if not first["decision"]:
                await service.decide(
                    actor,
                    run_id,
                    ReviewDecision(
                        proposal_id=first["proposal_id"],
                        expected_revision=first["revision"],
                        decision="accept",
                        title=excerpt,
                        product_id=None,
                        reason="保留模型选出的开箱区间；标题改为真实原话，商品归属留待确认。",
                    ),
                )
            second = next((p for p in proposals if p["proposal_id"] == "0:1"), None)
            if second and not second["decision"]:
                await service.decide(
                    actor,
                    run_id,
                    ReviewDecision(
                        proposal_id=second["proposal_id"],
                        expected_revision=second["revision"],
                        decision="reject",
                        reason="I think it is original 是个人推测，不能作为商品正品证据。",
                    ),
                )
            run = await service.get(actor, run_id)
            async with db.session() as session:
                count = await session.scalar(select(func.count()).select_from(UsageCall))
            report = {
                "generation_state": run["generation_state"],
                "review_state": run["state"],
                "decisions": [
                    {"proposal_id": p["proposal_id"], "decision": p["decision"], "reason": p["review_reason"]}
                    for p in (await service.proposals(actor, run_id))["items"]
                ],
                "accepted_candidates": len(run["candidates"]),
                "all_case_model_submissions": count,
                "new_provider_submissions": 0,
                "note": "人工修正并确认一条开箱候选，驳回一条真实性推测；不将原自动校验失败标为自动成功。",
            }
            (ROOT / "docs/evidence/analysis-review.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            ledger.data["analysis_run_id"] = str(run_id)
            ledger.save()
            print(json.dumps(report, ensure_ascii=False))
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
