"""Untrusted browser reports. A receipt never becomes a server artifact by assertion."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import DateTime, ForeignKey, String, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.contracts import Actor, DomainError
from app.core.db import Base
from app.dependencies.auth import get_actor
from app.features.clips.models import ClipRevision
from app.features.clips.service import ClipService
from app.features.sources.service import SourceService
from app.jobs.service import digest


class ClientRenderReceipt(Base):
    __tablename__ = "client_render_receipts"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.sources.id"), index=True)
    clip_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.clips.id"), index=True)
    clip_revision_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.clip_revisions.id"))
    input_hash: Mapped[str] = mapped_column(String(64))
    report: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReportedFile(Strict):
    sha256: str = Field(pattern="^[a-f0-9]{64}$")
    size_bytes: int = Field(ge=1, le=64 * 1024**2, strict=True)


class ReportedMedia(Strict):
    width: int = Field(ge=2, le=1280, strict=True)
    height: int = Field(ge=2, le=720, strict=True)
    duration_ms: int = Field(gt=0, le=60000, strict=True)
    video_codec: Literal["h264"]
    audio_codec: Literal["aac"] | None


class NewReceipt(Strict):
    id: UUID
    clip_revision_id: UUID
    revision_hash: str = Field(pattern="^[a-f0-9]{64}$")
    source_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    encoding: Literal["exact_h264_aac", "fast_copy"]
    verification: Literal["client_reported"] = "client_reported"
    media: ReportedMedia
    files: dict[str, ReportedFile]

    @model_validator(mode="after")
    def bounded_files(self):
        if set(self.files) != {
            "video.mp4",
            "cover.png",
            "subtitles.srt",
            "subtitles.vtt",
            "copy.md",
            "edit.json",
        }:
            raise ValueError("Invalid file paths")
        for name, file in self.files.items():
            if name != "video.mp4" and file.size_bytes > 8 * 1024**2:
                raise ValueError("Metadata/cover too large")
        return self


def view(row, current_revision=None):
    return {
        **row.report,
        "id": str(row.id),
        "clip_id": str(row.clip_id),
        "source_id": str(row.source_id),
        "verification": "client_reported",
        "stale": current_revision is not None and row.clip_revision_id != current_revision,
        "created_at": row.created_at.isoformat(),
    }


class ReceiptService(SourceService):
    async def create(self, actor, clip_id, body):
        async with self.db.session() as session:
            clip = await ClipService(self.db, self.cfg).owned_clip(session, actor, clip_id, lock=True)
            source = await self.owned(session, actor, clip.source_id)
            rev = await session.get(ClipRevision, body.clip_revision_id)
            if not rev or rev.clip_id != clip.id:
                raise DomainError(404, "revision_not_found", "版本不存在")
            if rev.document_hash != body.revision_hash or source.sha256 != body.source_sha256:
                raise DomainError(409, "receipt_mismatch", "回执与原片或切片版本不一致")
            expected = rev.document["range"]["end_ms"] - rev.document["range"]["start_ms"]
            if body.encoding == "exact_h264_aac" and abs(body.media.duration_ms - expected) > 50:
                raise DomainError(422, "receipt_duration", "回执时长与精确片段范围不一致")
            value = body.model_dump(mode="json")
            input_hash = digest(value)
            existing = await session.get(ClientRenderReceipt, body.id)
            if existing:
                if existing.owner_id != actor.user_id:
                    raise DomainError(404, "receipt_not_found", "回执不存在")
                if existing.input_hash != input_hash or existing.clip_id != clip.id:
                    raise DomainError(409, "receipt_conflict", "相同回执编号的内容不一致")
                return view(existing, clip.revision_id)
            row = ClientRenderReceipt(
                id=body.id,
                owner_id=actor.user_id,
                source_id=source.id,
                clip_id=clip.id,
                clip_revision_id=rev.id,
                input_hash=input_hash,
                report=value,
            )
            session.add(row)
            await session.flush()
            return view(row, clip.revision_id)

    async def list(self, actor, clip_id=None, offset=0, limit=50):
        async with self.db.session() as session:
            if clip_id:
                await ClipService(self.db, self.cfg).owned_clip(session, actor, clip_id)
            conditions = [ClientRenderReceipt.owner_id == actor.user_id]
            if clip_id:
                conditions.append(ClientRenderReceipt.clip_id == clip_id)
            total = await session.scalar(
                select(func.count()).select_from(ClientRenderReceipt).where(*conditions)
            )
            rows = await session.scalars(
                select(ClientRenderReceipt)
                .where(*conditions)
                .order_by(ClientRenderReceipt.created_at.desc())
                .offset(offset)
                .limit(limit)
            )
            items = []
            for row in rows:
                clip = await ClipService(self.db, self.cfg).owned_clip(session, actor, row.clip_id)
                items.append(view(row, clip.revision_id))
            return {"items": items, "total": total, "offset": offset, "limit": limit}


router = APIRouter(prefix="/api/v1", tags=["client-receipts"])
Owner = Annotated[Actor, Depends(get_actor)]


def service(request):
    return ReceiptService(request.app.state.db, request.app.state.settings)


@router.post("/clips/{clip_id}/local-receipts")
async def create(clip_id: UUID, body: NewReceipt, request: Request, actor: Owner):
    return await service(request).create(actor, clip_id, body)


@router.get("/clips/{clip_id}/local-receipts")
async def listing(clip_id: UUID, request: Request, actor: Owner):
    return await service(request).list(actor, clip_id)


@router.get("/local-receipts")
async def all_receipts(
    request: Request, actor: Owner, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)
):
    return await service(request).list(actor, offset=offset, limit=limit)
