import asyncio
import uuid
from datetime import datetime, timezone
from typing import Optional

import aiosmtplib
import dns.resolver
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import get_current_user
from app.database import get_db
from app.models.email_account import EmailAccount
from app.models.user import User
from app.services.email_sender import SMTP_PROVIDERS

router = APIRouter(prefix="/api/email-accounts", tags=["email-accounts"])


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class EmailAccountCreate(BaseModel):
    email_address: EmailStr
    display_name: str | None = None
    provider: str = "smtp"  # gmail / outlook / zoho / smtp / mailgun
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_username: str | None = None
    smtp_password: str | None = None
    imap_host: str | None = None
    imap_port: int | None = None
    imap_username: str | None = None
    imap_password: str | None = None
    mailgun_api_key: str | None = None
    mailgun_domain: str | None = None
    daily_limit: int = 50


class EmailAccountUpdate(BaseModel):
    display_name: str | None = None
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_username: str | None = None
    smtp_password: str | None = None
    imap_host: str | None = None
    imap_port: int | None = None
    imap_username: str | None = None
    imap_password: str | None = None
    mailgun_api_key: str | None = None
    mailgun_domain: str | None = None
    daily_limit: int | None = None
    is_active: bool | None = None


class EmailAccountResponse(BaseModel):
    id: uuid.UUID
    email_address: str
    display_name: str | None
    provider: str
    smtp_host: str | None
    smtp_port: int | None
    imap_host: str | None
    imap_port: int | None
    mailgun_domain: str | None
    daily_limit: int
    sent_today: int
    warmup_enabled: bool
    warmup_status: str
    health_status: str
    health_checked_at: datetime | None
    reputation_score: float | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ConnectionTestResponse(BaseModel):
    smtp_success: bool
    smtp_error: str | None = None
    imap_success: bool | None = None
    imap_error: str | None = None


class HealthResponse(BaseModel):
    health_status: str
    reputation_score: float | None
    sent_today: int
    daily_limit: int
    warmup_enabled: bool
    warmup_status: str
    health_checked_at: datetime | None


class DnsCheckResponse(BaseModel):
    spf: dict
    dkim: dict
    dmarc: dict


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("", response_model=list[EmailAccountResponse])
async def list_email_accounts(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EmailAccount)
        .where(EmailAccount.user_id == current_user.id)
        .order_by(EmailAccount.created_at.desc())
    )
    return result.scalars().all()


@router.post("", response_model=EmailAccountResponse, status_code=status.HTTP_201_CREATED)
async def create_email_account(
    body: EmailAccountCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    existing = await db.execute(
        select(EmailAccount).where(
            EmailAccount.user_id == current_user.id,
            EmailAccount.email_address == body.email_address,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email account already exists")

    account = EmailAccount(
        user_id=current_user.id,
        email_address=body.email_address,
        display_name=body.display_name,
        provider=body.provider,
        smtp_host=body.smtp_host,
        smtp_port=body.smtp_port,
        smtp_username=body.smtp_username,
        imap_host=body.imap_host,
        imap_port=body.imap_port,
        imap_username=body.imap_username,
        mailgun_domain=body.mailgun_domain,
        daily_limit=body.daily_limit,
    )

    # Set encrypted passwords via property setters
    if body.smtp_password:
        account.smtp_password = body.smtp_password
    if body.imap_password:
        account.imap_password = body.imap_password
    if body.mailgun_api_key:
        account.mailgun_api_key = body.mailgun_api_key

    db.add(account)
    await db.flush()
    await db.refresh(account)
    return account


@router.get("/{account_id}", response_model=EmailAccountResponse)
async def get_email_account(
    account_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EmailAccount).where(
            EmailAccount.id == account_id,
            EmailAccount.user_id == current_user.id,
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email account not found")
    return account


@router.put("/{account_id}", response_model=EmailAccountResponse)
async def update_email_account(
    account_id: uuid.UUID,
    body: EmailAccountUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EmailAccount).where(
            EmailAccount.id == account_id,
            EmailAccount.user_id == current_user.id,
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email account not found")

    update_data = body.model_dump(exclude_unset=True)

    # Handle encrypted fields via property setters
    encrypted_fields = {"smtp_password", "imap_password", "mailgun_api_key"}
    for field in encrypted_fields:
        if field in update_data:
            setattr(account, field, update_data.pop(field))

    for key, value in update_data.items():
        setattr(account, key, value)

    await db.flush()
    await db.refresh(account)
    return account


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_email_account(
    account_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EmailAccount).where(
            EmailAccount.id == account_id,
            EmailAccount.user_id == current_user.id,
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email account not found")
    await db.delete(account)
    await db.flush()


@router.post("/{account_id}/test", response_model=ConnectionTestResponse)
async def test_connection(
    account_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EmailAccount).where(
            EmailAccount.id == account_id,
            EmailAccount.user_id == current_user.id,
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email account not found")

    smtp_success = False
    smtp_error = None
    imap_success = None
    imap_error = None

    # Test SMTP
    provider = (account.provider or "custom").lower()
    provider_config = SMTP_PROVIDERS.get(provider, {})
    smtp_host = account.smtp_host or provider_config.get("host", "")
    smtp_port = account.smtp_port or provider_config.get("port", 587)

    if smtp_host:
        use_tls = provider_config.get("use_tls", smtp_port == 465)
        try:
            smtp = aiosmtplib.SMTP(hostname=smtp_host, port=smtp_port, use_tls=use_tls, timeout=15)
            await smtp.connect()
            if not use_tls:
                try:
                    await smtp.starttls()
                except Exception:
                    pass
            await smtp.login(account.smtp_username or account.email_address, account.smtp_password)
            await smtp.quit()
            smtp_success = True
        except aiosmtplib.SMTPAuthenticationError as exc:
            smtp_error = f"Authentication failed: {exc}"
        except aiosmtplib.SMTPConnectError as exc:
            smtp_error = f"Connection failed: {exc}"
        except Exception as exc:
            smtp_error = str(exc)
    else:
        smtp_error = "No SMTP host configured"

    # Test IMAP
    imap_host = account.imap_host
    if imap_host:
        import imaplib
        try:
            loop = asyncio.get_event_loop()
            imap_port = account.imap_port or 993
            imap = await loop.run_in_executor(None, lambda: imaplib.IMAP4_SSL(imap_host, imap_port))
            await loop.run_in_executor(
                None,
                lambda: imap.login(
                    account.imap_username or account.email_address,
                    account.imap_password or account.smtp_password,
                ),
            )
            await loop.run_in_executor(None, imap.logout)
            imap_success = True
        except Exception as exc:
            imap_success = False
            imap_error = str(exc)

    # Update account health
    account.health_status = "healthy" if smtp_success else "error"
    account.health_checked_at = datetime.now(timezone.utc)
    await db.flush()

    return ConnectionTestResponse(
        smtp_success=smtp_success,
        smtp_error=smtp_error,
        imap_success=imap_success,
        imap_error=imap_error,
    )


@router.get("/{account_id}/health", response_model=HealthResponse)
async def get_health(
    account_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EmailAccount).where(
            EmailAccount.id == account_id,
            EmailAccount.user_id == current_user.id,
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email account not found")

    return HealthResponse(
        health_status=account.health_status,
        reputation_score=account.reputation_score,
        sent_today=account.sent_today,
        daily_limit=account.daily_limit,
        warmup_enabled=account.warmup_enabled,
        warmup_status=account.warmup_status,
        health_checked_at=account.health_checked_at,
    )


@router.post("/{account_id}/dns-check", response_model=DnsCheckResponse)
async def check_dns(
    account_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EmailAccount).where(
            EmailAccount.id == account_id,
            EmailAccount.user_id == current_user.id,
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email account not found")

    domain = account.email_address.split("@")[1]
    resolver = dns.resolver.Resolver()
    resolver.timeout = 5.0
    resolver.lifetime = 5.0
    loop = asyncio.get_event_loop()

    # Check SPF
    spf_result = {"found": False, "record": None, "valid": False}
    try:
        answers = await loop.run_in_executor(None, lambda: resolver.resolve(domain, "TXT"))
        for record in answers:
            txt = record.to_text().strip('"')
            if "v=spf1" in txt:
                spf_result = {"found": True, "record": txt, "valid": True}
                break
    except Exception:
        pass

    # Check DKIM (common selectors)
    dkim_result = {"found": False, "record": None, "valid": False}
    dkim_selectors = ["google", "default", "selector1", "selector2", "dkim", "mail", "k1"]
    for selector in dkim_selectors:
        try:
            dkim_domain = f"{selector}._domainkey.{domain}"
            answers = await loop.run_in_executor(None, lambda d=dkim_domain: resolver.resolve(d, "TXT"))
            for record in answers:
                txt = record.to_text().strip('"')
                if "v=DKIM1" in txt or "p=" in txt:
                    dkim_result = {"found": True, "record": txt[:200], "valid": True, "selector": selector}
                    break
            if dkim_result["found"]:
                break
        except Exception:
            continue

    # Check DMARC
    dmarc_result = {"found": False, "record": None, "valid": False}
    try:
        dmarc_domain = f"_dmarc.{domain}"
        answers = await loop.run_in_executor(None, lambda: resolver.resolve(dmarc_domain, "TXT"))
        for record in answers:
            txt = record.to_text().strip('"')
            if "v=DMARC1" in txt:
                dmarc_result = {"found": True, "record": txt, "valid": True}
                break
    except Exception:
        pass

    return DnsCheckResponse(spf=spf_result, dkim=dkim_result, dmarc=dmarc_result)
