from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.core.db import Base


class RenderArtifact(Base):
    __tablename__ = "render_artifacts"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.sources.id"), index=True)
    source_revision_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.source_revisions.id"))
    clip_id: Mapped[UUID | None] = mapped_column(ForeignKey("clipper.clips.id"), nullable=True, index=True)
    clip_revision_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("clipper.clip_revisions.id"), nullable=True
    )
    job_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.jobs.id"), unique=True)
    kind: Mapped[str] = mapped_column(String(20))
    verification: Mapped[str] = mapped_column(String(30))
    storage_key: Mapped[str] = mapped_column(String(400))
    source_hash: Mapped[str] = mapped_column(String(64))
    document_hash: Mapped[str] = mapped_column(String(64))
    document: Mapped[dict] = mapped_column(JSONB)
    manifest: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
