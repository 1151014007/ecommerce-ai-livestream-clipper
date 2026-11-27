from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.core.db import Base


class TranscriptRevision(Base):
    __tablename__ = "transcript_revisions"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.sources.id"), index=True)
    source_revision_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.source_revisions.id"))
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    number: Mapped[int]
    parent_id: Mapped[UUID | None] = mapped_column(nullable=True)
    origin: Mapped[str] = mapped_column(String(20))
    segments: Mapped[list] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("source_id", "number"),)


class TranscriptHead(Base):
    __tablename__ = "transcript_heads"
    source_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.sources.id"), primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    revision_id: Mapped[UUID] = mapped_column()
    number: Mapped[int]
