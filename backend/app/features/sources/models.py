from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Source(Base):
    __tablename__ = "sources"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    mode: Mapped[str] = mapped_column(String(20))
    filename: Mapped[str] = mapped_column(String(200))
    revision: Mapped[int] = mapped_column(default=0)
    revision_id: Mapped[UUID | None] = mapped_column(nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    media_info: Mapped[dict] = mapped_column(JSONB, default=dict)
    rights: Mapped[dict] = mapped_column(JSONB, default=dict)
    rights_version: Mapped[int] = mapped_column(default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SourceRevision(Base):
    __tablename__ = "source_revisions"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.sources.id"), index=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    number: Mapped[int]
    manifest: Mapped[dict] = mapped_column(JSONB)
    input_hash: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("source_id", "number"),)


class SourceFile(Base):
    __tablename__ = "source_files"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.sources.id"), unique=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    storage_key: Mapped[str] = mapped_column(String(400))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    mime: Mapped[str] = mapped_column(String(80))


class Upload(Base):
    __tablename__ = "uploads"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.sources.id"), index=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    base_revision: Mapped[int]
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    part_size: Mapped[int] = mapped_column(default=4 * 1024**2)
    state: Mapped[str] = mapped_column(String(20), default="open")
    completed_revision_id: Mapped[UUID | None] = mapped_column(nullable=True)


class UploadPart(Base):
    __tablename__ = "upload_parts"
    upload_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.uploads.id"), primary_key=True)
    index: Mapped[int] = mapped_column(primary_key=True)
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(400))


class AudioChunk(Base):
    __tablename__ = "audio_chunks"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.sources.id"), index=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    sequence: Mapped[int]
    media_start_ms: Mapped[int]
    media_end_ms: Mapped[int]
    storage_key: Mapped[str] = mapped_column(String(400))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int]
    info: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (UniqueConstraint("source_id", "sequence"),)
