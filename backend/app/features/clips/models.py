from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.core.db import Base


class Clip(Base):
    __tablename__ = "clips"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.sources.id"), index=True)
    revision_id: Mapped[UUID | None] = mapped_column(nullable=True)
    number: Mapped[int] = mapped_column(default=0)
    active_render_id: Mapped[UUID | None] = mapped_column(nullable=True)
    approved_revision_id: Mapped[UUID | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClipRevision(Base):
    __tablename__ = "clip_revisions"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    clip_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.clips.id"), index=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    number: Mapped[int]
    document: Mapped[dict] = mapped_column(JSONB)
    document_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("clip_id", "number"),)


class ClipOutput(Base):
    __tablename__ = "clip_outputs"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    clip_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.clips.id"), index=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    base_revision_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.clip_revisions.id"))
    kind: Mapped[str] = mapped_column(String(30))
    value: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
