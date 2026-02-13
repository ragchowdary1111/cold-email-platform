import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import get_current_user
from app.database import get_db
from app.models.email_account import EmailAccount
from app.models.warmup import WarmupConfig, WarmupEmail
from app.models.user import User
from app.services.warmup_engine import WarmupEngine

router = APIRouter(prefix="/api/warmup", tags=["warmup"])

warmup_engine = WarmupEngine()


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class WarmupConfigUpdate(BaseModel):
    start_volume: int | None = None
    max_volume: int | None = None
    daily_increase: int | None = None
    target_days: int | None = None
    reply_rate_target: float | None = None


class WarmupStatusResponse(BaseModel):
    account_id: uuid.UUID
    email_address: str
    status: str
    current_volume: int
    max_volume: int
    warmup_days_completed: int
    target_days: int
    started_at: datetime | None
    reputation_score: float | None


class WarmupDetailResponse(BaseModel):
    id: uuid.UUID
    email_account_id: uuid.UUID
    email_address: str
    start_volume: int
    max_volume: int
    daily_increase: int
    current_volume: int
    warmup_days_completed: int
    target_days: int
    status: str
    reply_rate_target: float
    started_at: datetime | None
    paused_at: datetime | None
    completed_at: datetime | None
    reputation_score: float | None


class WarmupEmailResponse(BaseModel):
    id: uuid.UUID
    from_account_id: uuid.UUID
    to_email: str
    subject: str
    direction: str
    is_replied: bool
    replied_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class WarmupHistoryResponse(BaseModel):
    items: list[WarmupEmailResponse]
    total: int


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _get_account_for_user(
    account_id: uuid.UUID, user: User, db: AsyncSession
) -> EmailAccount:
    result = await db.execute(
        select(EmailAccount).where(
            EmailAccount.id == account_id,
            EmailAccount.user_id == user.id,
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email account not found")
    return account


async def _get_or_create_config(
    account_id: uuid.UUID, db: AsyncSession
) -> WarmupConfig:
    result = await db.execute(
        select(WarmupConfig).where(WarmupConfig.email_account_id == account_id)
    )
    config = result.scalar_one_or_none()
    if not config:
        config = WarmupConfig(email_account_id=account_id)
        db.add(config)
        await db.flush()
        await db.refresh(config)
    return config


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("", response_model=list[WarmupStatusResponse])
async def get_all_warmup_status(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EmailAccount, WarmupConfig)
        .outerjoin(WarmupConfig, WarmupConfig.email_account_id == EmailAccount.id)
        .where(EmailAccount.user_id == current_user.id)
        .order_by(EmailAccount.created_at.desc())
    )
    rows = result.all()

    items = []
    for account, config in rows:
        reputation = None
        if config:
            try:
                reputation = await warmup_engine.calculate_reputation(config, db)
            except Exception:
                pass

        items.append(
            WarmupStatusResponse(
                account_id=account.id,
                email_address=account.email_address,
                status=config.status if config else "idle",
                current_volume=config.current_volume if config else 0,
                max_volume=config.max_volume if config else 50,
                warmup_days_completed=config.warmup_days_completed if config else 0,
                target_days=config.target_days if config else 30,
                started_at=config.started_at if config else None,
                reputation_score=reputation,
            )
        )

    return items


@router.get("/{account_id}", response_model=WarmupDetailResponse)
async def get_warmup_detail(
    account_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = await _get_account_for_user(account_id, current_user, db)
    config = await _get_or_create_config(account_id, db)

    reputation = None
    try:
        reputation = await warmup_engine.calculate_reputation(config, db)
    except Exception:
        pass

    return WarmupDetailResponse(
        id=config.id,
        email_account_id=config.email_account_id,
        email_address=account.email_address,
        start_volume=config.start_volume,
        max_volume=config.max_volume,
        daily_increase=config.daily_increase,
        current_volume=config.current_volume,
        warmup_days_completed=config.warmup_days_completed,
        target_days=config.target_days,
        status=config.status,
        reply_rate_target=config.reply_rate_target,
        started_at=config.started_at,
        paused_at=config.paused_at,
        completed_at=config.completed_at,
        reputation_score=reputation,
    )


@router.post("/{account_id}/start", response_model=WarmupDetailResponse)
async def start_warmup(
    account_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = await _get_account_for_user(account_id, current_user, db)
    config = await _get_or_create_config(account_id, db)

    if config.status == "active":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Warmup is already active")

    config.status = "active"
    config.started_at = datetime.now(timezone.utc)
    config.paused_at = None

    account.warmup_enabled = True
    account.warmup_status = "warming"

    await db.flush()
    await db.refresh(config)

    return WarmupDetailResponse(
        id=config.id,
        email_account_id=config.email_account_id,
        email_address=account.email_address,
        start_volume=config.start_volume,
        max_volume=config.max_volume,
        daily_increase=config.daily_increase,
        current_volume=config.current_volume,
        warmup_days_completed=config.warmup_days_completed,
        target_days=config.target_days,
        status=config.status,
        reply_rate_target=config.reply_rate_target,
        started_at=config.started_at,
        paused_at=config.paused_at,
        completed_at=config.completed_at,
        reputation_score=None,
    )


@router.post("/{account_id}/stop", response_model=WarmupDetailResponse)
async def stop_warmup(
    account_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = await _get_account_for_user(account_id, current_user, db)
    config = await _get_or_create_config(account_id, db)

    config.status = "idle"
    config.completed_at = datetime.now(timezone.utc)

    account.warmup_enabled = False
    account.warmup_status = "idle"

    await db.flush()
    await db.refresh(config)

    return WarmupDetailResponse(
        id=config.id,
        email_account_id=config.email_account_id,
        email_address=account.email_address,
        start_volume=config.start_volume,
        max_volume=config.max_volume,
        daily_increase=config.daily_increase,
        current_volume=config.current_volume,
        warmup_days_completed=config.warmup_days_completed,
        target_days=config.target_days,
        status=config.status,
        reply_rate_target=config.reply_rate_target,
        started_at=config.started_at,
        paused_at=config.paused_at,
        completed_at=config.completed_at,
        reputation_score=None,
    )


@router.post("/{account_id}/pause", response_model=WarmupDetailResponse)
async def pause_warmup(
    account_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = await _get_account_for_user(account_id, current_user, db)
    config = await _get_or_create_config(account_id, db)

    if config.status != "active":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Warmup is not active")

    config.status = "paused"
    config.paused_at = datetime.now(timezone.utc)

    account.warmup_status = "idle"

    await db.flush()
    await db.refresh(config)

    return WarmupDetailResponse(
        id=config.id,
        email_account_id=config.email_account_id,
        email_address=account.email_address,
        start_volume=config.start_volume,
        max_volume=config.max_volume,
        daily_increase=config.daily_increase,
        current_volume=config.current_volume,
        warmup_days_completed=config.warmup_days_completed,
        target_days=config.target_days,
        status=config.status,
        reply_rate_target=config.reply_rate_target,
        started_at=config.started_at,
        paused_at=config.paused_at,
        completed_at=config.completed_at,
        reputation_score=None,
    )


@router.put("/{account_id}/config", response_model=WarmupDetailResponse)
async def update_warmup_config(
    account_id: uuid.UUID,
    body: WarmupConfigUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    account = await _get_account_for_user(account_id, current_user, db)
    config = await _get_or_create_config(account_id, db)

    update_data = body.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(config, key, value)

    await db.flush()
    await db.refresh(config)

    return WarmupDetailResponse(
        id=config.id,
        email_account_id=config.email_account_id,
        email_address=account.email_address,
        start_volume=config.start_volume,
        max_volume=config.max_volume,
        daily_increase=config.daily_increase,
        current_volume=config.current_volume,
        warmup_days_completed=config.warmup_days_completed,
        target_days=config.target_days,
        status=config.status,
        reply_rate_target=config.reply_rate_target,
        started_at=config.started_at,
        paused_at=config.paused_at,
        completed_at=config.completed_at,
        reputation_score=None,
    )


@router.get("/{account_id}/history", response_model=WarmupHistoryResponse)
async def get_warmup_history(
    account_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_account_for_user(account_id, current_user, db)
    config = await _get_or_create_config(account_id, db)

    count_result = await db.execute(
        select(func.count(WarmupEmail.id)).where(WarmupEmail.warmup_config_id == config.id)
    )
    total = count_result.scalar() or 0

    result = await db.execute(
        select(WarmupEmail)
        .where(WarmupEmail.warmup_config_id == config.id)
        .order_by(WarmupEmail.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    emails = result.scalars().all()

    return WarmupHistoryResponse(items=emails, total=total)
