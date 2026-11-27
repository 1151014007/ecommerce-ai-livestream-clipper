"""Reuse the already-paid showcase transcript. No provider calls. Dry-run by default."""

import argparse
import asyncio
import hashlib
import json
import shutil
import subprocess
from uuid import UUID
from zipfile import ZipFile
from sqlalchemy import func, select
from app.contracts import Actor
from app.core.config import ROOT, get_settings
from app.core.db import Database
from app.features.clips.schemas import ClipDocument
from app.features.clips.service import ClipService
from app.features.exports.approval import ApprovalService
from app.features.exports.schemas import ApproveClip
from app.features.exports.service import ExportService
from app.features.products.schemas import EditProduct
from app.features.products.service import ProductService
from app.features.renders.service import RenderService
from app.features.sources.schemas import UpdateRights
from app.features.sources.service import SourceService
from app.features.transcripts.service import TranscriptService
from app.jobs.load import load_handlers
from app.jobs.models import Job, UsageCall
from app.jobs.service import JobService
from app.jobs.worker import Worker
from app.models import User
from scripts.verify_cloud_case import CaseLedger


async def main(execute):
    cfg = get_settings()
    if cfg.cloud_enabled:
        raise RuntimeError("Keep CLOUD_ENABLED=false: this verifier only reuses saved data")
    db = Database(cfg.database_url)
    state_path = ROOT / ".local/showcase/case.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with CaseLedger(ROOT / ".local/cloud-case/case.json") as ledger:
            source_id = UUID(ledger.data["source_id"])
            async with db.session() as session:
                user = await session.scalar(select(User).where(User.username == cfg.bootstrap_admin_username))
                actor = Actor(user.id)

                async def calls():
                    return await session.scalar(
                        select(func.count())
                        .select_from(UsageCall)
                        .join(Job, UsageCall.job_id == Job.id)
                        .where(Job.source_id == source_id)
                    )

                before = await calls()
            if before != 3:
                raise RuntimeError("Expected exactly the existing three paid case requests")
            transcript = await TranscriptService(db, cfg).get(actor, source_id)
            if not execute:
                print(
                    json.dumps(
                        {
                            "dry_run": True,
                            "existing_paid_requests": before,
                            "segments": len(transcript["segments"]),
                            "new_model_calls": 0,
                        }
                    )
                )
                return
            sources = SourceService(db, cfg)
            source = await sources.get(actor, source_id)
            rights = {
                "status": "license_checked",
                "author": "Devidutta sahoo",
                "source_url": "https://commons.wikimedia.org/wiki/File:SJ4000_unboxing.webm",
                "license": "CC BY 3.0",
                "note": "原视频00:15–01:30的75秒节选；剪辑、裁切并添加字幕。保留作者与许可，不代表品牌背书或真实性鉴定。",
            }
            if any(source["rights"].get(k) != v for k, v in rights.items()):
                source = await sources.update_rights(
                    actor,
                    source_id,
                    UpdateRights(expected_rights_version=source["rights_version"], rights=rights),
                )
            recipes = [
                ("SJ4000 · 包装细节", 19160, 25000, "3:4"),
                ("SJ4000 · 拆封与机身", 38750, 53500, "9:16"),
            ]
            chosen = [
                s
                for s in transcript["segments"]
                if any(start <= s["start_ms"] < end for _, start, end, _ in recipes)
            ]
            catalog = ProductService(db, cfg)
            product = next(
                p
                for p in (await catalog.list(actor, source_id))["items"]
                if p["id"] == ledger.data["product_id"]
            )
            segment_ids = [s["id"] for s in chosen]
            if (
                not product["confirmed"]
                or product["segment_ids"] != segment_ids
                or product["transcript_revision_id"] != transcript["id"]
            ):
                product = await catalog.save(
                    actor,
                    source_id,
                    EditProduct(
                        expected_version=product["version"],
                        sku="CAM-SJ4000",
                        name="SJ4000 运动相机",
                        keywords=["SJ4000", "相机", "开箱"],
                        confirmed=True,
                        archived=False,
                        segment_ids=segment_ids,
                        expected_transcript_revision_id=transcript["id"],
                    ),
                    UUID(product["id"]),
                )
            state = (
                json.loads(state_path.read_text(encoding="utf8")) if state_path.exists() else {"clips": []}
            )
            clips = ClipService(db, cfg)
            jobs = JobService(db, cfg)
            worker = Worker(jobs, load_handlers(db, cfg), "bounded-showcase-verifier")

            async def run(quote, prefix):
                if quote["requests"] != 0:
                    raise RuntimeError("Unexpected paid job refused")
                job = await jobs.submit(actor, quote["id"], prefix + quote["input_hash"])
                await worker.run_once(UUID(job["id"]))
                final = await jobs.get(actor, job["id"])
                if final["state"] != "succeeded":
                    raise RuntimeError("Local showcase job did not succeed: " + final["state"])
                return final["result"]

            approval_ids = []
            for index, (title, start, end, ratio) in enumerate(recipes):
                if len(state["clips"]) > index:
                    clip = await clips.get(actor, UUID(state["clips"][index]))
                else:
                    lines = [s for s in chosen if s["start_ms"] < end and s["end_ms"] > start]
                    document = ClipDocument(
                        source_id=source_id,
                        transcript_revision_id=transcript["id"],
                        segment_ids=[s["id"] for s in lines],
                        product_id=product["id"],
                        title=title,
                        range={"start_ms": start, "end_ms": end},
                        ratio=ratio,
                        crop_center={"x": 0.55, "y": 0.5},
                        cover_ms=start + 300,
                        cover_text=title,
                        copy="查看 SJ4000 的真实开箱画面与原声讲解。片段经过裁切和字幕整理，商品归属由操作员核对。",
                        cues=[{k: s[k] for k in ("id", "start_ms", "end_ms", "text")} for s in lines],
                    )
                    clip = await clips.save(actor, source_id, document)
                    state["clips"].append(clip["id"])
                    state_path.write_text(json.dumps(state), encoding="utf8")
                result = await run(
                    await RenderService(db, cfg).plan(actor, UUID(clip["id"]), UUID(clip["revision_id"])),
                    "showcase-render:",
                )
                approval_service = ApprovalService(db, cfg)
                inspection = await approval_service.inspect(actor, UUID(clip["id"]))
                approval = await approval_service.approve(
                    actor,
                    UUID(clip["id"]),
                    ApproveClip(
                        review_digest=inspection["review_digest"],
                        expected_revision_id=clip["revision_id"],
                        artifact_id=result["artifact_id"],
                        reviewed_content=True,
                        reviewed_rights=True,
                    ),
                )
                approval_ids.append(UUID(approval["id"]))
            exports = ExportService(db, cfg)
            result = await run(await exports.plan(actor, approval_ids), "showcase-package:")
            bundle = await exports.get(actor, UUID(result["export_id"]))
            path = await exports.file(actor, UUID(bundle["id"]))
            with ZipFile(path) as archive:
                manifest = json.loads(archive.read("manifest.json"))
                assert len(manifest["completed"]) == 2
                for item in manifest["completed"]:
                    for entry in item["files"]:
                        data = archive.read(entry["path"])
                        assert hashlib.sha256(data).hexdigest() == entry["sha256"]
                        assert len(data) == entry["size_bytes"]
                        if entry["path"].endswith("/video.mp4"):
                            local = state_path.parent / (item["clip_id"] + ".mp4")
                            local.write_bytes(data)
                            subprocess.run(
                                [
                                    cfg.ffmpeg_bin,
                                    "-v",
                                    "error",
                                    "-xerror",
                                    "-i",
                                    str(local),
                                    "-f",
                                    "null",
                                    "-",
                                ],
                                check=True,
                                capture_output=True,
                                timeout=60,
                            )
            async with db.session() as session:
                after = await session.scalar(
                    select(func.count())
                    .select_from(UsageCall)
                    .join(Job, UsageCall.job_id == Job.id)
                    .where(Job.source_id == source_id)
                )
            assert before == after == 3
            state.update(source_id=str(source_id), export_id=bundle["id"])
            state_path.write_text(json.dumps(state), encoding="utf8")
            examples = ROOT / "examples"
            examples.mkdir(exist_ok=True)
            shutil.copyfile(path, examples / "sj4000-reviewed-clips.zip")
            report = {
                "source_sha256": source["sha256"],
                "source_duration_ms": source["duration_ms"],
                "clips": [
                    {"title": title, "range_ms": [start, end], "ratio": ratio}
                    for title, start, end, ratio in recipes
                ],
                "selection": "existing saved transcript, operator-reviewed ranges; no new automatic candidate claim",
                "paid_case_requests_total": after,
                "new_model_calls": 0,
                "package_sha256": bundle["sha256"],
                "package_bytes": bundle["size_bytes"],
                "independent_hash_and_decode": "passed",
                "source_license": "CC BY 3.0",
                "native_captions": "saved provider timings; no human word-level gold standard",
            }
            (ROOT / "docs/evidence/real-case-release.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
            )
            print(json.dumps(report, ensure_ascii=False))
    finally:
        await db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    asyncio.run(main(parser.parse_args().execute))
