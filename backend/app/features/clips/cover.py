import shutil
from uuid import UUID, uuid4
from typing import Annotated
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from app.contracts import Actor, DomainError
from app.dependencies.auth import get_actor
from app.features.clips.models import ClipRevision
from app.features.clips.schemas import ExpectedRevision
from app.features.clips.service import ClipService
from app.features.renders.models import RenderArtifact
from app.features.renders.service import RenderService
from app.jobs.service import Command, JobService
from app.media.ffmpeg import render_cover_media


class CoverService(RenderService):
    async def plan(self, actor, clip_id, expected):
        async with self.db.session() as session:
            clip = await ClipService(self.db, self.cfg).owned_clip(session, actor, clip_id)
            source, _, _ = await self.original(session, actor, clip.source_id)
            if clip.revision_id != expected:
                raise DomainError(409, "clip_changed", "切片已被修改")
            rev = await session.get(ClipRevision, expected)
            return await JobService(self.db, self.cfg).quote(
                actor,
                Command(
                    "cover",
                    source.id,
                    source.revision_id,
                    {
                        "clip_id": str(clip.id),
                        "clip_revision_id": str(rev.id),
                        "document_hash": rev.document_hash,
                    },
                    0,
                    {"clip_head": {"clip_id": str(clip.id), "revision_id": str(rev.id)}},
                ),
            )

    async def render(self, context, command):
        payload = command["payload"]
        jobs = context.service
        lease = context.lease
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
                return {"artifact_id": str(existing.id), "verification": existing.verification}
            source, file, path = await self.original(session, actor, UUID(command["source_id"]))
            if str(source.revision_id) != command["source_revision_id"]:
                raise DomainError(409, "source_changed", "原始内容已变更")
            clip = await ClipService(self.db, self.cfg).owned_clip(session, actor, UUID(payload["clip_id"]))
            rev = await session.get(ClipRevision, UUID(payload["clip_revision_id"]))
            if not rev or rev.clip_id != clip.id or rev.document_hash != payload["document_hash"]:
                raise DomainError(409, "clip_changed", "封面配方不一致")
            doc = rev.document
            info = source.media_info
            source_revision_id = source.revision_id
            source_hash = file.sha256
        artifact_id = uuid4()
        key = f"artifacts/{actor.user_id}/{artifact_id}"
        output = self.store.path(key)

        async def check():
            async with self.db.session() as session:
                current = await jobs.check_lease(session, lease)
                if current.cancel_requested:
                    raise DomainError(409, "cancelled", "任务已取消")

        try:
            manifest = await render_cover_media(path, doc, info, output, self.cfg, cancel_check=check)
            async with self.db.session() as session:
                job = await jobs.check_lease(session, lease)
                if job.cancel_requested:
                    raise DomainError(409, "cancelled", "任务已取消")
                source = await self.owned(session, actor, source.id, lock=True)
                if source.revision_id != source_revision_id:
                    raise DomainError(409, "source_changed", "原始内容已变更")
                row = RenderArtifact(
                    id=artifact_id,
                    owner_id=actor.user_id,
                    source_id=source.id,
                    source_revision_id=source_revision_id,
                    clip_id=clip.id,
                    clip_revision_id=rev.id,
                    job_id=job.id,
                    kind="cover",
                    verification="server_decoded",
                    storage_key=key,
                    source_hash=source_hash,
                    document_hash=rev.document_hash,
                    document=doc,
                    manifest=manifest,
                )
                session.add(row)
                await session.flush()
                recorded = await ClipService(self.db, self.cfg).record_output(
                    actor, clip.id, rev.id, "cover", {"artifact_id": str(row.id)}, session
                )
                job.result = {
                    "artifact_id": str(row.id),
                    "output_id": recorded["id"],
                    "current": recorded["adopted"],
                }
                jobs.event(session, job, "cover_frame_verified", {"artifact_id": str(row.id)})
                return job.result
        except BaseException:
            keep = True
            try:
                async with self.db.session() as session:
                    keep = await session.get(RenderArtifact, artifact_id) is not None
            except BaseException:
                pass
            if not keep and output.is_dir():
                shutil.rmtree(output)
            raise


class CoverHandler:
    def __init__(self, db, cfg):
        self.service = CoverService(db, cfg)

    async def __call__(self, context, command):
        return await self.service.render(context, command)


router = APIRouter(prefix="/api/v1/clips", tags=["clip-cover"])
Owner = Annotated[Actor, Depends(get_actor)]


@router.post("/{clip_id}/cover/quote")
async def plan(clip_id: UUID, body: ExpectedRevision, request: Request, actor: Owner):
    return await CoverService(request.app.state.db, request.app.state.settings).plan(
        actor, clip_id, body.expected_revision_id
    )
