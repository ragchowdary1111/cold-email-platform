import uuid
from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import io

from app.api.auth import get_current_user
from app.database import get_db
from app.models.campaign import Campaign
from app.models.user import User
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/api/analytics", tags=["analytics"])

analytics_service = AnalyticsService()


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class DashboardResponse(BaseModel):
    total_contacts: int
    active_campaigns: int
    total_sent: int
    total_opens: int
    total_replies: int
    total_bounces: int
    avg_open_rate: float
    avg_reply_rate: float
    avg_bounce_rate: float
    accounts_healthy: int
    accounts_total: int


class TimeSeriesPoint(BaseModel):
    date: str
    count: int


class TimeSeriesResponse(BaseModel):
    metric: str
    data: list[TimeSeriesPoint]


class BestTimesResponse(BaseModel):
    heatmap: list[dict]
    best_day: int
    best_day_name: str
    best_hour: int
    total_data_points: int


class CampaignComparisonItem(BaseModel):
    campaign_id: str
    name: str
    status: str
    sent: int
    opens: int
    clicks: int
    replies: int
    bounces: int
    open_rate: float
    click_rate: float
    reply_rate: float
    bounce_rate: float


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/dashboard", response_model=DashboardResponse)
async def get_dashboard(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stats = await analytics_service.get_dashboard_stats(str(current_user.id), db)
    return DashboardResponse(**stats)


@router.get("/campaigns/{campaign_id}")
async def get_campaign_analytics(
    campaign_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.user_id == current_user.id)
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    return await analytics_service.get_campaign_analytics(str(campaign_id), db)


@router.get("/time-series", response_model=TimeSeriesResponse)
async def get_time_series(
    campaign_id: uuid.UUID = Query(...),
    metric: str = Query("sent", pattern="^(sent|opened|clicked|replied|bounced)$"),
    days: int = Query(30, ge=1, le=365),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.user_id == current_user.id)
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=days)

    data = await analytics_service.get_time_series(
        str(campaign_id), metric, start_date, end_date, db
    )

    return TimeSeriesResponse(
        metric=metric,
        data=[TimeSeriesPoint(**point) for point in data],
    )


@router.get("/best-times", response_model=BestTimesResponse)
async def get_best_times(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    data = await analytics_service.get_best_send_times(str(current_user.id), db)
    return BestTimesResponse(**data)


@router.get("/comparison", response_model=list[CampaignComparisonItem])
async def compare_campaigns(
    campaign_ids: str = Query(..., description="Comma-separated campaign UUIDs"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ids = [cid.strip() for cid in campaign_ids.split(",") if cid.strip()]
    if not ids:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No campaign IDs provided")

    # Verify ownership of all campaigns
    for cid in ids:
        try:
            uuid.UUID(cid)
        except ValueError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid UUID: {cid}")

        result = await db.execute(
            select(Campaign).where(Campaign.id == uuid.UUID(cid), Campaign.user_id == current_user.id)
        )
        if not result.scalar_one_or_none():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Campaign {cid} not found")

    data = await analytics_service.get_campaign_comparison(ids, db)
    return [CampaignComparisonItem(**item) for item in data]


@router.get("/export/{campaign_id}")
async def export_report(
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

    csv_bytes = await analytics_service.export_report(str(campaign_id), "csv", db)

    return StreamingResponse(
        io.BytesIO(csv_bytes),
        media_type="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename={campaign.name}_report.csv",
        },
    )
