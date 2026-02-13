import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class WarmupConfig(Base):
    __tablename__ = "warmup_configs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email_account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("email_accounts.id", ondelete="CASCADE"), unique=True, nullable=False)

    start_volume: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    max_volume: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    daily_increase: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    current_volume: Mapped[int] = mapped_column(Integer, default=5, nullable=False)

    warmup_days_completed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    target_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)

    status: Mapped[str] = mapped_column(String(20), default="idle", nullable=False)  # idle / active / paused / completed
    reply_rate_target: Mapped[float] = mapped_column(Float, default=0.3, nullable=False)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    email_account = relationship("EmailAccount", back_populates="warmup_config")
    warmup_emails = relationship("WarmupEmail", back_populates="warmup_config", cascade="all, delete-orphan")


class WarmupEmail(Base):
    __tablename__ = "warmup_emails"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    warmup_config_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("warmup_configs.id", ondelete="CASCADE"), nullable=False, index=True)
    from_account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    to_email: Mapped[str] = mapped_column(String(320), nullable=False)

    subject: Mapped[str] = mapped_column(String(998), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)  # sent / received

    is_replied: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    warmup_config = relationship("WarmupConfig", back_populates="warmup_emails")
