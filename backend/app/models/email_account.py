import uuid
from datetime import datetime

from cryptography.fernet import Fernet
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import settings
from app.database import Base

_fernet = Fernet(settings.FERNET_KEY.encode() if isinstance(settings.FERNET_KEY, str) else settings.FERNET_KEY)


def encrypt_value(value: str | None) -> str | None:
    if value is None:
        return None
    return _fernet.encrypt(value.encode()).decode()


def decrypt_value(value: str | None) -> str | None:
    if value is None:
        return None
    return _fernet.decrypt(value.encode()).decode()


class EmailAccount(Base):
    __tablename__ = "email_accounts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    email_address: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    display_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    provider: Mapped[str] = mapped_column(String(20), nullable=False, default="smtp")  # gmail / outlook / zoho / smtp / mailgun

    smtp_host: Mapped[str | None] = mapped_column(String(255), nullable=True)
    smtp_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    smtp_username: Mapped[str | None] = mapped_column(String(320), nullable=True)
    _smtp_password: Mapped[str | None] = mapped_column("smtp_password", String(1024), nullable=True)

    imap_host: Mapped[str | None] = mapped_column(String(255), nullable=True)
    imap_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    imap_username: Mapped[str | None] = mapped_column(String(320), nullable=True)
    _imap_password: Mapped[str | None] = mapped_column("imap_password", String(1024), nullable=True)

    _mailgun_api_key: Mapped[str | None] = mapped_column("mailgun_api_key", String(1024), nullable=True)
    mailgun_domain: Mapped[str | None] = mapped_column(String(255), nullable=True)

    daily_limit: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    sent_today: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    warmup_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    warmup_status: Mapped[str] = mapped_column(String(20), default="idle", nullable=False)  # idle / warming / warmed

    health_status: Mapped[str] = mapped_column(String(20), default="healthy", nullable=False)  # healthy / warning / error
    health_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reputation_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    user = relationship("User", back_populates="email_accounts")
    warmup_config = relationship("WarmupConfig", back_populates="email_account", uselist=False, cascade="all, delete-orphan")

    @property
    def smtp_password(self) -> str | None:
        return decrypt_value(self._smtp_password)

    @smtp_password.setter
    def smtp_password(self, value: str | None) -> None:
        self._smtp_password = encrypt_value(value)

    @property
    def imap_password(self) -> str | None:
        return decrypt_value(self._imap_password)

    @imap_password.setter
    def imap_password(self, value: str | None) -> None:
        self._imap_password = encrypt_value(value)

    @property
    def mailgun_api_key(self) -> str | None:
        return decrypt_value(self._mailgun_api_key)

    @mailgun_api_key.setter
    def mailgun_api_key(self, value: str | None) -> None:
        self._mailgun_api_key = encrypt_value(value)
