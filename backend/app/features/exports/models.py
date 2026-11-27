from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import BigInteger, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.core.db import Base


class ClipApproval(Base):
    __tablename__ = "clip_approvals"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.sources.id"), index=True)
    clip_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.clips.id"), index=True)
    clip_revision_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.clip_revisions.id"))
    artifact_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.render_artifacts.id"))
    document_hash: Mapped[str] = mapped_column(String(64))
    source_hash: Mapped[str] = mapped_column(String(64))
    rights_hash: Mapped[str] = mapped_column(String(64))
    product_hash: Mapped[str] = mapped_column(String(64))
    input_hash: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("owner_id", "input_hash"),)


class Export(Base):
    __tablename__ = "exports"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.sources.id"), index=True)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.jobs.id"), unique=True)
    state: Mapped[str] = mapped_column(String(30))
    storage_key: Mapped[str] = mapped_column(String(400))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    manifest: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ReceiptVideoUpload(Base):
    __tablename__ = "receipt_video_uploads"
    receipt_id: Mapped[UUID] = mapped_column(
        ForeignKey("clipper.client_render_receipts.id"), primary_key=True
    )
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    storage_key: Mapped[str] = mapped_column(String(400))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    verified_artifact_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("clipper.render_artifacts.id"), nullable=True
    )
