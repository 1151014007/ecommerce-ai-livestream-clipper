from uuid import UUID, uuid4
from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.core.db import Base


class Product(Base):
    __tablename__ = "products"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.sources.id"), index=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("clipper.users.id"), index=True)
    sku: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(100))
    keywords: Mapped[list] = mapped_column(JSONB, default=list)
    confirmed: Mapped[bool] = mapped_column(default=False)
    archived: Mapped[bool] = mapped_column(default=False)
    version: Mapped[int] = mapped_column(default=0)
    transcript_revision_id: Mapped[UUID | None] = mapped_column(nullable=True)
    segment_ids: Mapped[list] = mapped_column(JSONB, default=list)
    __table_args__ = (UniqueConstraint("source_id", "sku"),)
