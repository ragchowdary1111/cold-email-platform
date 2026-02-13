import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.auth import get_current_user
from app.database import get_db
from app.models.campaign import Campaign, CampaignContact, CampaignStep
from app.models.contact import Contact, ContactList, ContactListMembership
from app.models.user import User
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/api/campaigns", tags=["campaigns"])

analytics_service = AnalyticsService()


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class CampaignCreate(BaseModel):
    name: str
    campaign_type: str = "cold_outreach"
    email_account_ids: list[str] | None = None
    contact_list_id: uuid.UUID | None = None
    timezone: str = "UTC"
    schedule_start_time: str | None = None
    schedule_end_time: str | None = None
    schedule_days: list[int] | None = None
    stop_on_reply: bool = True
    stop_on_click: bool = False
    daily_limit: int = 100
    ab_testing_enabled: bool = False
    winning_metric: str | None = None


class CampaignUpdate(BaseModel):
    name: str | None = None
    email_account_ids: list[str] | None = None
    contact_list_id: uuid.UUID | None = None
    timezone: str | None = None
    schedule_start_time: str | None = None
    schedule_end_time: str | None = None
    schedule_days: list[int] | None = None
    stop_on_reply: bool | None = None
    stop_on_click: bool | None = None
    daily_limit: int | None = None
    ab_testing_enabled: bool | None = None
    winning_metric: str | None = None


class CampaignStepCreate(BaseModel):
    step_number: int
    step_type: str = "initial"
    subject: str | None = None
    body_html: str | None = None
    body_text: str | None = None
    delay_days: int = 0
    delay_hours: int = 0
    condition_type: str = "none"
    variant: str | None = None


class CampaignStepUpdate(BaseModel):
    subject: str | None = None
    body_html: str | None = None
    body_text: str | None = None
    delay_days: int | None = None
    delay_hours: int | None = None
    condition_type: str | None = None
    variant: str | None = None
    is_active: bool | None = None


class StepResponse(BaseModel):
    id: uuid.UUID
    campaign_id: uuid.UUID
    step_number: int
    step_type: str
    subject: str | None
    body_html: str | None
    body_text: str | None
    delay_days: int
    delay_hours: int
    condition_type: str
    variant: str | None
    sent_count: int
    opened_count: int
    clicked_count: int
    replied_count: int
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class CampaignResponse(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    campaign_type: str
    email_account_ids: list | None
    contact_list_id: uuid.UUID | None
    timezone: str
    schedule_start_time: str | None
    schedule_end_time: str | None
    schedule_days: list | None
    stop_on_reply: bool
    stop_on_click: bool
    daily_limit: int
    total_sent: int
    total_opened: int
    total_clicked: int
    total_replied: int
    total_bounced: int
    ab_testing_enabled: bool
    winning_metric: str | None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    completed_at: datetime | None

    model_config = {"from_attributes": True}


class CampaignListResponse(BaseModel):
    items: list[CampaignResponse]
    total: int


class CampaignContactResponse(BaseModel):
    id: uuid.UUID
    contact_id: uuid.UUID
    email: str
    first_name: str | None
    last_name: str | None
    company: str | None
    current_step: int
    status: str
    sent_at: datetime | None
    opened_at: datetime | None
    clicked_at: datetime | None
    replied_at: datetime | None
    bounced_at: datetime | None


class CampaignContactsListResponse(BaseModel):
    items: list[CampaignContactResponse]
    total: int


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("", response_model=CampaignListResponse)
async def list_campaigns(
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    query = select(Campaign).where(Campaign.user_id == current_user.id)
    count_query = select(func.count(Campaign.id)).where(Campaign.user_id == current_user.id)

    if status_filter:
        query = query.where(Campaign.status == status_filter)
        count_query = count_query.where(Campaign.status == status_filter)

    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    result = await db.execute(
        query.order_by(Campaign.created_at.desc()).limit(limit).offset(offset)
    )
    campaigns = result.scalars().all()

    return CampaignListResponse(items=campaigns, total=total)


@router.post("", response_model=CampaignResponse, status_code=status.HTTP_201_CREATED)
async def create_campaign(
    body: CampaignCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    campaign = Campaign(
        user_id=current_user.id,
        name=body.name,
        campaign_type=body.campaign_type,
        email_account_ids=body.email_account_ids,
        contact_list_id=body.contact_list_id,
        timezone=body.timezone,
        schedule_start_time=body.schedule_start_time,
        schedule_end_time=body.schedule_end_time,
        schedule_days=body.schedule_days,
        stop_on_reply=body.stop_on_reply,
        stop_on_click=body.stop_on_click,
        daily_limit=body.daily_limit,
        ab_testing_enabled=body.ab_testing_enabled,
        winning_metric=body.winning_metric,
    )
    db.add(campaign)
    await db.flush()
    await db.refresh(campaign)
    return campaign


@router.get("/{campaign_id}", response_model=CampaignResponse)
async def get_campaign(
    campaign_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.user_id == current_user.id)
    )
    campaign = result.scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    return campaign


@router.put("/{campaign_id}", response_model=CampaignResponse)
async def update_campaign(
    campaign_id: uuid.UUID,
    body: CampaignUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.user_id == current_user.id)
    )
    campaign = result.scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    if campaign.status not in ("draft", "paused"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Can only edit campaigns in draft or paused status",
        )

    update_data = body.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(campaign, key, value)

    await db.flush()
    await db.refresh(campaign)
    return campaign


@router.delete("/{campaign_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_campaign(
    campaign_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.user_id == current_user.id)
    )
    campaign = result.scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    if campaign.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Can only delete campaigns in draft status",
        )

    await db.delete(campaign)
    await db.flush()


@router.post("/{campaign_id}/start", response_model=CampaignResponse)
async def start_campaign(
    campaign_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.user_id == current_user.id)
    )
    campaign = result.scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    if campaign.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Can only start campaigns in draft status",
        )

    # Check that there is at least one step
    steps_result = await db.execute(
        select(func.count(CampaignStep.id)).where(CampaignStep.campaign_id == campaign_id)
    )
    step_count = steps_result.scalar() or 0
    if step_count == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Campaign must have at least one step")

    # Check that there are email accounts assigned
    if not campaign.email_account_ids:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Campaign must have at least one email account")

    # Populate campaign_contacts from the contact list
    if campaign.contact_list_id:
        memberships = await db.execute(
            select(ContactListMembership.contact_id).where(
                ContactListMembership.list_id == campaign.contact_list_id
            )
        )
        contact_ids = [row[0] for row in memberships.all()]

        for contact_id in contact_ids:
            existing = await db.execute(
                select(CampaignContact).where(
                    CampaignContact.campaign_id == campaign_id,
                    CampaignContact.contact_id == contact_id,
                )
            )
            if not existing.scalar_one_or_none():
                cc = CampaignContact(
                    campaign_id=campaign_id,
                    contact_id=contact_id,
                    current_step=1,
                    status="pending",
                )
                db.add(cc)

    campaign.status = "active"
    campaign.started_at = datetime.now(timezone.utc)

    await db.flush()
    await db.refresh(campaign)
    return campaign


@router.post("/{campaign_id}/pause", response_model=CampaignResponse)
async def pause_campaign(
    campaign_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.user_id == current_user.id)
    )
    campaign = result.scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    if campaign.status != "active":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Can only pause active campaigns")

    campaign.status = "paused"
    await db.flush()
    await db.refresh(campaign)
    return campaign


@router.post("/{campaign_id}/resume", response_model=CampaignResponse)
async def resume_campaign(
    campaign_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.user_id == current_user.id)
    )
    campaign = result.scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    if campaign.status != "paused":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Can only resume paused campaigns")

    campaign.status = "active"
    await db.flush()
    await db.refresh(campaign)
    return campaign


@router.get("/{campaign_id}/steps", response_model=list[StepResponse])
async def get_campaign_steps(
    campaign_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Verify campaign ownership
    campaign_result = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.user_id == current_user.id)
    )
    if not campaign_result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    result = await db.execute(
        select(CampaignStep)
        .where(CampaignStep.campaign_id == campaign_id)
        .order_by(CampaignStep.step_number.asc())
    )
    return result.scalars().all()


@router.post("/{campaign_id}/steps", response_model=StepResponse, status_code=status.HTTP_201_CREATED)
async def create_step(
    campaign_id: uuid.UUID,
    body: CampaignStepCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    campaign_result = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.user_id == current_user.id)
    )
    campaign = campaign_result.scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    if campaign.status not in ("draft", "paused"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Can only add steps to draft or paused campaigns",
        )

    step = CampaignStep(
        campaign_id=campaign_id,
        step_number=body.step_number,
        step_type=body.step_type,
        subject=body.subject,
        body_html=body.body_html,
        body_text=body.body_text,
        delay_days=body.delay_days,
        delay_hours=body.delay_hours,
        condition_type=body.condition_type,
        variant=body.variant,
    )
    db.add(step)
    await db.flush()
    await db.refresh(step)
    return step


@router.put("/{campaign_id}/steps/{step_id}", response_model=StepResponse)
async def update_step(
    campaign_id: uuid.UUID,
    step_id: uuid.UUID,
    body: CampaignStepUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    campaign_result = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.user_id == current_user.id)
    )
    campaign = campaign_result.scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    step_result = await db.execute(
        select(CampaignStep).where(CampaignStep.id == step_id, CampaignStep.campaign_id == campaign_id)
    )
    step = step_result.scalar_one_or_none()
    if not step:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Step not found")

    update_data = body.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(step, key, value)

    await db.flush()
    await db.refresh(step)
    return step


@router.delete("/{campaign_id}/steps/{step_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_step(
    campaign_id: uuid.UUID,
    step_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    campaign_result = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.user_id == current_user.id)
    )
    campaign = campaign_result.scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    if campaign.status not in ("draft", "paused"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Can only delete steps from draft or paused campaigns",
        )

    step_result = await db.execute(
        select(CampaignStep).where(CampaignStep.id == step_id, CampaignStep.campaign_id == campaign_id)
    )
    step = step_result.scalar_one_or_none()
    if not step:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Step not found")

    await db.delete(step)
    await db.flush()


@router.get("/{campaign_id}/contacts", response_model=CampaignContactsListResponse)
async def get_campaign_contacts(
    campaign_id: uuid.UUID,
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    campaign_result = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.user_id == current_user.id)
    )
    if not campaign_result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    query = (
        select(CampaignContact, Contact)
        .join(Contact, Contact.id == CampaignContact.contact_id)
        .where(CampaignContact.campaign_id == campaign_id)
    )
    count_query = select(func.count(CampaignContact.id)).where(
        CampaignContact.campaign_id == campaign_id
    )

    if status_filter:
        query = query.where(CampaignContact.status == status_filter)
        count_query = count_query.where(CampaignContact.status == status_filter)

    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    result = await db.execute(query.order_by(CampaignContact.sent_at.desc().nullslast()).limit(limit).offset(offset))
    rows = result.all()

    items = []
    for cc, contact in rows:
        items.append(
            CampaignContactResponse(
                id=cc.id,
                contact_id=cc.contact_id,
                email=contact.email,
                first_name=contact.first_name,
                last_name=contact.last_name,
                company=contact.company,
                current_step=cc.current_step,
                status=cc.status,
                sent_at=cc.sent_at,
                opened_at=cc.opened_at,
                clicked_at=cc.clicked_at,
                replied_at=cc.replied_at,
                bounced_at=cc.bounced_at,
            )
        )

    return CampaignContactsListResponse(items=items, total=total)


@router.get("/{campaign_id}/analytics")
async def get_campaign_analytics(
    campaign_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    campaign_result = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.user_id == current_user.id)
    )
    if not campaign_result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    return await analytics_service.get_campaign_analytics(str(campaign_id), db)
