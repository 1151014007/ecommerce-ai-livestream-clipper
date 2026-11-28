from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.core.db import Base


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.jobs.id"), unique=True)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.sources.id"), index=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    transcript_revision_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.transcript_revisions.id"))
    products_hash: Mapped[str] = mapped_column(String(64))
    products_snapshot: Mapped[list] = mapped_column(JSONB)
    candidates: Mapped[list] = mapped_column(JSONB, default=list)
    state: Mapped[str] = mapped_column(String(40), default="running")
    total_batches: Mapped[int]
    completed_batches: Mapped[int] = mapped_column(default=0)
    failed_batches: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AnalysisBatch(Base):
    __tablename__ = "analysis_batches"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.analysis_runs.id"), index=True)
    sequence: Mapped[int]
    input_hash: Mapped[str] = mapped_column(String(64))
    checkpoint_step_id: Mapped[UUID | None] = mapped_column(ForeignKey("clipper.job_steps.id"), nullable=True)
    state: Mapped[str] = mapped_column(String(40), default="pending")
    candidates: Mapped[list] = mapped_column(JSONB, default=list)
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    __table_args__ = (UniqueConstraint("run_id", "sequence"),)
