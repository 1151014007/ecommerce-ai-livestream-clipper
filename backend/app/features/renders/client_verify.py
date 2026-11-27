import asyncio
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
from typing import Annotated
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from app.contracts import Actor, DomainError
from app.dependencies.auth import get_actor
from app.features.clips.models import ClipRevision
from app.features.clips.service import ClipService
from app.features.exports.models import ReceiptVideoUpload
from app.features.exports.manifest import file_hash
from app.features.renders.models import RenderArtifact
from app.features.renders.receipts import ClientRenderReceipt
from app.features.renders.service import RenderService
from app.jobs.service import Command, JobService
from app.media.cover import caption_cover
from app.media.ffmpeg import Encoder, MAX_VIDEO, hashes
from app.media.probe import probe
from app.media.subtitles import subtitles


async def verify_finished(path, doc, report, output, cfg, check):
    if output.exists():
        raise DomainError(409, "artifact_exists", "产物目录已存在")
    expected = report["files"]["video.mp4"]
    if await asyncio.to_thread(file_hash, path) != expected:
        raise DomainError(409, "upload_integrity", "上传成片的哈希不一致")
    media = await probe(path, cfg, extension="mp4")
    if (
        media["video_codec"] != "h264"
        or media["audio_codec"] not in {None, "aac"}
        or not 0 < media["duration_ms"] <= 60000
        or media["width"] > 1280
        or media["height"] > 720
    ):
        raise DomainError(422, "finished_format", "成片须为60秒以内、720p以内的H.264/AAC MP4")
    claimed = report["media"]
    if (
        media["width"] != claimed["width"]
        or media["height"] != claimed["height"]
        or abs(media["duration_ms"] - claimed["duration_ms"]) > 50
        or media["audio_codec"] != claimed["audio_codec"]
    ):
        raise DomainError(409, "finished_report_mismatch", "实际成片与浏览器回执的尺寸、时长或音轨不一致")
    target = doc["range"]["end_ms"] - doc["range"]["start_ms"]
    if report["encoding"] == "exact_h264_aac" and abs(media["duration_ms"] - target) > 50:
        raise DomainError(409, "finished_range", "成片时长不符合当前精确切片范围")
    if doc["ratio"] != "original":
        a, b = map(int, doc["ratio"].split(":"))
        if media["width"] * b != media["height"] * a:
            raise DomainError(409, "finished_ratio", "成片比例与编辑配方不一致")
    if abs(float(media["pts_start_seconds"])) > 0.05:
        raise DomainError(422, "finished_timebase", "请上传以零为起点导出的成片")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".stage-", dir=output.parent) as temp:
        stage = Path(temp)
        encoder = Encoder(cfg, stage, check)
        await encoder.check()
        await asyncio.to_thread(shutil.copyfile, path, stage / "video.mp4")
        await encoder.run(
            [
                "-xerror",
                "-protocol_whitelist",
                "file,pipe",
                "-f",
                "mov",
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
        srt, vtt = subtitles(doc)
        (stage / "subtitles.srt").write_text(srt, encoding="utf8")
        (stage / "subtitles.vtt").write_text(vtt, encoding="utf8")
        frame = max(0, min(doc["cover_ms"] - doc["range"]["start_ms"], media["duration_ms"] - 34))
        await encoder.run(
            [
                "-protocol_whitelist",
                "file,pipe",
                "-ss",
                f"{frame / 1000:.3f}",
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
        if files["video.mp4"] != expected:
            raise DomainError(409, "upload_integrity", "核验期间成片发生变化")
        await encoder.check()
        publish = stage / "published"
        publish.mkdir()
        for name in files:
            os.replace(stage / name, publish / name)
        os.rename(publish, output)
        return {
            "media": media,
            "files": files,
            "verification": "server_decoded",
            "source_verification": "client_reported",
            "encoding": report["encoding"],
            "origin": "browser_finished_upload",
            "content_validation": "decode_and_hash_only",
        }


class ClientVerificationService(RenderService):
    async def receipt(self, session, actor, receipt_id):
        row = await session.scalar(
            select(ClientRenderReceipt).where(
                ClientRenderReceipt.id == receipt_id, ClientRenderReceipt.owner_id == actor.user_id
            )
        )
        if not row:
            raise DomainError(404, "receipt_not_found", "本机回执不存在")
        return row

    async def upload(self, actor, receipt_id, request):
        async with self.db.session() as session:
            receipt = await self.receipt(session, actor, receipt_id)
            expected = receipt.report["files"]["video.mp4"]
        key = f"client-videos/{actor.user_id.hex}/{receipt_id.hex}/video.mp4"
        target = self.store.path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(".tmp-" + uuid4().hex[:16])
        size = 0
        hasher = hashlib.sha256()
        try:
            with temp.open("xb") as file:
                async for block in request.stream():
                    size += len(block)
                    if size > MAX_VIDEO:
                        raise DomainError(413, "finished_size", "成片上传不能超过64 MiB")
                    file.write(block)
                    hasher.update(block)
            actual = {"size_bytes": size, "sha256": hasher.hexdigest()}
            if actual != expected:
                raise DomainError(409, "upload_integrity", "上传成片与回执的大小或哈希不一致")
            async with self.db.session() as session:
                await session.refresh(await self.receipt(session, actor, receipt_id), with_for_update=True)
                existing = await session.get(ReceiptVideoUpload, receipt_id)
                if existing:
                    if existing.owner_id != actor.user_id:
                        raise DomainError(404, "receipt_not_found", "回执不存在")
                    if existing.sha256 != actual["sha256"]:
                        raise DomainError(409, "upload_conflict", "成片已变更")
                    if not target.is_file():
                        os.replace(temp, target)
                else:
                    os.replace(temp, target)
                    session.add(
                        ReceiptVideoUpload(
                            receipt_id=receipt_id, owner_id=actor.user_id, storage_key=key, **actual
                        )
                    )
            return {
                "receipt_id": str(receipt_id),
                "uploaded": True,
                "size_bytes": size,
                "verification": "pending_server_decode",
            }
        finally:
            temp.unlink(missing_ok=True)

    async def plan(self, actor, receipt_id):
        async with self.db.session() as session:
            receipt = await self.receipt(session, actor, receipt_id)
            clip = await ClipService(self.db, self.cfg).owned_clip(session, actor, receipt.clip_id)
            source = await self.owned(session, actor, clip.source_id)
            upload = await session.get(ReceiptVideoUpload, receipt.id)
            if (
                not upload
                or upload.owner_id != actor.user_id
                or not self.store.path(upload.storage_key).is_file()
            ):
                raise DomainError(409, "finished_upload_required", "先上传与回执一致的MP4成片")
            if clip.revision_id != receipt.clip_revision_id:
                raise DomainError(409, "receipt_outdated", "此回执属于旧稿，请重新导出当前版本")
            return await JobService(self.db, self.cfg).quote(
                actor,
                Command(
                    "render",
                    source.id,
                    source.revision_id,
                    {
                        "operation": "verify_client",
                        "receipt_id": str(receipt.id),
                        "clip_id": str(clip.id),
                        "clip_revision_id": str(clip.revision_id),
                        "document_hash": receipt.report["revision_hash"],
                    },
                    0,
                    {"clip_head": {"clip_id": str(clip.id), "revision_id": str(clip.revision_id)}},
                ),
            )

    async def render(self, context, command):
        jobs = context.service
        lease = context.lease
        payload = command["payload"]
        async with self.db.session() as session:
            job = await jobs.check_lease(session, lease)
            actor = Actor(job.owner_id)
            if job.cancel_requested:
                raise DomainError(409, "cancelled", "任务已取消")
            existing = await session.scalar(
                select(RenderArtifact).where(
                    RenderArtifact.job_id == job.id, RenderArtifact.owner_id == actor.user_id
                )
            )
            if existing:
                return {"artifact_id": str(existing.id), "verification": "server_decoded"}
            receipt = await self.receipt(session, actor, UUID(payload["receipt_id"]))
            upload = await session.get(ReceiptVideoUpload, receipt.id)
            if not upload or upload.owner_id != actor.user_id:
                raise DomainError(404, "finished_not_found", "上传成片不存在")
            clip = await ClipService(self.db, self.cfg).owned_clip(session, actor, receipt.clip_id)
            rev = await session.get(ClipRevision, receipt.clip_revision_id)
            source = await self.owned(session, actor, receipt.source_id)
            if (
                rev.document_hash != payload["document_hash"]
                or str(source.revision_id) != command["source_revision_id"]
            ):
                raise DomainError(409, "finished_inputs_changed", "核验输入已经变化")
            path = self.store.path(upload.storage_key)
            doc = rev.document
            report = receipt.report
            source_hash = source.sha256
            source_rev = source.revision_id

        async def check():
            async with self.db.session() as session:
                current = await jobs.check_lease(session, lease)
                if current.cancel_requested:
                    raise DomainError(409, "cancelled", "任务已取消")

        aid = uuid4()
        key = f"artifacts/{actor.user_id}/{aid}"
        output = self.store.path(key)
        try:
            manifest = await verify_finished(path, doc, report, output, self.cfg, check)
            async with self.db.session() as session:
                job = await jobs.check_lease(session, lease)
                if job.cancel_requested:
                    raise DomainError(409, "cancelled", "任务已取消")
                source = await self.owned(session, actor, source.id, lock=True)
                if source.revision_id != source_rev:
                    raise DomainError(409, "source_changed", "原片信息已经变化")
                row = RenderArtifact(
                    id=aid,
                    owner_id=actor.user_id,
                    source_id=source.id,
                    source_revision_id=source_rev,
                    clip_id=clip.id,
                    clip_revision_id=rev.id,
                    job_id=job.id,
                    kind="verified_upload",
                    verification="server_decoded",
                    storage_key=key,
                    source_hash=source_hash,
                    document_hash=rev.document_hash,
                    document=doc,
                    manifest={**manifest, "receipt_id": str(receipt.id)},
                )
                session.add(row)
                await session.flush()
                published = await ClipService(self.db, self.cfg).record_output(
                    actor, clip.id, rev.id, "render", {"artifact_id": str(aid)}, session
                )
                staged = await session.get(ReceiptVideoUpload, receipt.id)
                staged.verified_artifact_id = aid
                job.result = {
                    "artifact_id": str(aid),
                    "verification": "server_decoded",
                    "adopted": published["adopted"],
                }
                jobs.event(session, job, "finished_video_decoded", {"artifact_id": str(aid)})
                result = dict(job.result)
            return result
        except BaseException:
            keep = True
            try:
                async with self.db.session() as session:
                    keep = await session.get(RenderArtifact, aid) is not None
            except BaseException:
                pass
            if not keep and output.is_dir():
                shutil.rmtree(output)
            raise


router = APIRouter(prefix="/api/v1/local-receipts", tags=["finished-video-verification"])
Owner = Annotated[Actor, Depends(get_actor)]


def service(request):
    return ClientVerificationService(request.app.state.db, request.app.state.settings)


@router.put("/{receipt_id}/video")
async def upload(receipt_id: UUID, request: Request, actor: Owner):
    return await service(request).upload(actor, receipt_id, request)


@router.post("/{receipt_id}/verify/quote")
async def plan(receipt_id: UUID, request: Request, actor: Owner):
    return await service(request).plan(actor, receipt_id)
