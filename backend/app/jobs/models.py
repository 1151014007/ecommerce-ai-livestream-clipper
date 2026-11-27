from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Quote(Base):
    __tablename__ = 'quotes'
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey('clipper.users.id'), index=True)
    command: Mapped[dict] = mapped_column(JSONB)
    input_hash: Mapped[str] = mapped_column(String(64))
    config_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BudgetDay(Base):
    __tablename__ = 'budget_days'
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    held: Mapped[float] = mapped_column(Numeric(16, 4), default=0)
    spent: Mapped[float] = mapped_column(Numeric(16, 4), default=0)


class Job(Base):
    __tablename__ = 'jobs'
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey('clipper.users.id'), index=True)
    source_id: Mapped[UUID] = mapped_column(ForeignKey('clipper.sources.id'), index=True)
    quote_id: Mapped[UUID] = mapped_column(ForeignKey('clipper.quotes.id'), unique=True)
    idempotency_key: Mapped[str] = mapped_column(String(160))
    input_hash: Mapped[str] = mapped_column(String(64))
    command: Mapped[dict] = mapped_column(JSONB)
    kind: Mapped[str] = mapped_column(String(40))
    state: Mapped[str] = mapped_column(String(40), default='queued', index=True)
    worker_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    fence: Mapped[int] = mapped_column(default=0)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    reserved_day: Mapped[date] = mapped_column(Date)
    reserved_credits: Mapped[float] = mapped_column(Numeric(16, 4), default=0)
    call_count: Mapped[int] = mapped_column(default=0)
    event_seq: Mapped[int] = mapped_column(default=0)
    result: Mapped[dict] = mapped_column(JSONB, default=dict)
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint('owner_id', 'idempotency_key'),)


class JobStep(Base):
    __tablename__ = 'job_steps'
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    job_id: Mapped[UUID] = mapped_column(ForeignKey('clipper.jobs.id'), index=True)
    step_key: Mapped[str] = mapped_column(String(160))
    input_hash: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(30))
    request_key: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    __table_args__ = (UniqueConstraint('job_id', 'step_key'),)


class UsageCall(Base):
    __tablename__ = 'usage_calls'
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    job_id: Mapped[UUID] = mapped_column(ForeignKey('clipper.jobs.id'), index=True)
    step_id: Mapped[UUID] = mapped_column(ForeignKey('clipper.job_steps.id'), unique=True)
    state: Mapped[str] = mapped_column(String(30))
    held_credits: Mapped[float] = mapped_column(Numeric(16, 4))
    provider_usage: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class JobEvent(Base):
    __tablename__ = 'job_events'
    job_id: Mapped[UUID] = mapped_column(ForeignKey('clipper.jobs.id'), primary_key=True)
    seq: Mapped[int] = mapped_column(primary_key=True)
    event: Mapped[str] = mapped_column(String(60))
    data: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
