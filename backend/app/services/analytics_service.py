"""
Analytics service for campaign reporting and dashboard statistics.

Provides aggregated metrics, time-series data, send-time analysis,
campaign comparisons, and CSV report exports.
"""

import csv
import io
import logging
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional

from sqlalchemy import select, func, extract, case, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.campaign import Campaign, CampaignContact, CampaignStep
from app.models.contact import Contact
from app.models.email_account import EmailAccount
from app.models.tracking import TrackingEvent

logger = logging.getLogger(__name__)


class AnalyticsService:
    """Campaign analytics, dashboard stats, and reporting."""

    async def get_dashboard_stats(self, user_id: str, db: AsyncSession) -> Dict:
        """Get overview statistics for the user's dashboard.

        Args:
            user_id: The user UUID.
            db: Async database session.

        Returns:
            Dict with total_contacts, active_campaigns, total_sent,
            avg_open_rate, avg_reply_rate, and account_health summary.
        """
        # Total contacts across all campaigns
        contacts_result = await db.execute(
            select(func.count(func.distinct(CampaignContact.contact_id)))
            .join(Campaign, Campaign.id == CampaignContact.campaign_id)
            .where(Campaign.user_id == user_id)
        )
        total_contacts = contacts_result.scalar() or 0

        # Active campaigns
        active_result = await db.execute(
            select(func.count(Campaign.id)).where(
                Campaign.user_id == user_id,
                Campaign.status == "active",
            )
        )
        active_campaigns = active_result.scalar() or 0

        # Total emails sent
        sent_result = await db.execute(
            select(func.count(CampaignContact.id))
            .join(Campaign, Campaign.id == CampaignContact.campaign_id)
            .where(
                Campaign.user_id == user_id,
                CampaignContact.sent_at.isnot(None),
            )
        )
        total_sent = sent_result.scalar() or 0

        # Total opens
        opens_result = await db.execute(
            select(func.count(CampaignContact.id))
            .join(Campaign, Campaign.id == CampaignContact.campaign_id)
            .where(
                Campaign.user_id == user_id,
                CampaignContact.opened_at.isnot(None),
            )
        )
        total_opens = opens_result.scalar() or 0

        # Total replies
        replies_result = await db.execute(
            select(func.count(CampaignContact.id))
            .join(Campaign, Campaign.id == CampaignContact.campaign_id)
            .where(
                Campaign.user_id == user_id,
                CampaignContact.replied_at.isnot(None),
            )
        )
        total_replies = replies_result.scalar() or 0

        # Total bounces
        bounces_result = await db.execute(
            select(func.count(CampaignContact.id))
            .join(Campaign, Campaign.id == CampaignContact.campaign_id)
            .where(
                Campaign.user_id == user_id,
                CampaignContact.status == "bounced",
            )
        )
        total_bounces = bounces_result.scalar() or 0

        avg_open_rate = (total_opens / total_sent * 100) if total_sent > 0 else 0.0
        avg_reply_rate = (total_replies / total_sent * 100) if total_sent > 0 else 0.0
        avg_bounce_rate = (total_bounces / total_sent * 100) if total_sent > 0 else 0.0

        # Email account health summary
        healthy_result = await db.execute(
            select(func.count(EmailAccount.id)).where(
                EmailAccount.user_id == user_id,
                EmailAccount.health_status == "healthy",
            )
        )
        healthy_accounts = healthy_result.scalar() or 0

        total_accounts_result = await db.execute(
            select(func.count(EmailAccount.id)).where(
                EmailAccount.user_id == user_id,
                EmailAccount.is_active == True,
            )
        )
        total_accounts = total_accounts_result.scalar() or 0

        return {
            "total_contacts": total_contacts,
            "active_campaigns": active_campaigns,
            "total_sent": total_sent,
            "total_opens": total_opens,
            "total_replies": total_replies,
            "total_bounces": total_bounces,
            "avg_open_rate": round(avg_open_rate, 2),
            "avg_reply_rate": round(avg_reply_rate, 2),
            "avg_bounce_rate": round(avg_bounce_rate, 2),
            "accounts_healthy": healthy_accounts,
            "accounts_total": total_accounts,
        }

    async def get_campaign_analytics(
        self, campaign_id: str, db: AsyncSession
    ) -> Dict:
        """Get detailed analytics for a specific campaign.

        Includes per-step stats, overall rates, and daily activity data.

        Args:
            campaign_id: The campaign UUID.
            db: Async database session.

        Returns:
            Dict with overview stats, per_step stats, and daily_activity data.
        """
        # Overall stats
        total_result = await db.execute(
            select(func.count(CampaignContact.id)).where(
                CampaignContact.campaign_id == campaign_id
            )
        )
        total = total_result.scalar() or 0

        sent_result = await db.execute(
            select(func.count(CampaignContact.id)).where(
                CampaignContact.campaign_id == campaign_id,
                CampaignContact.sent_at.isnot(None),
            )
        )
        sent = sent_result.scalar() or 0

        opens_result = await db.execute(
            select(func.count(CampaignContact.id)).where(
                CampaignContact.campaign_id == campaign_id,
                CampaignContact.opened_at.isnot(None),
            )
        )
        opens = opens_result.scalar() or 0

        clicks_result = await db.execute(
            select(func.count(CampaignContact.id)).where(
                CampaignContact.campaign_id == campaign_id,
                CampaignContact.clicked_at.isnot(None),
            )
        )
        clicks = clicks_result.scalar() or 0

        replies_result = await db.execute(
            select(func.count(CampaignContact.id)).where(
                CampaignContact.campaign_id == campaign_id,
                CampaignContact.replied_at.isnot(None),
            )
        )
        replies = replies_result.scalar() or 0

        bounces_result = await db.execute(
            select(func.count(CampaignContact.id)).where(
                CampaignContact.campaign_id == campaign_id,
                CampaignContact.status == "bounced",
            )
        )
        bounces = bounces_result.scalar() or 0

        # Per-step stats
        steps_result = await db.execute(
            select(CampaignStep).where(
                CampaignStep.campaign_id == campaign_id
            ).order_by(CampaignStep.step_number.asc())
        )
        steps = steps_result.scalars().all()

        per_step_stats = []
        for step in steps:
            step_sent = await db.execute(
                select(func.count(CampaignContact.id)).where(
                    CampaignContact.campaign_id == campaign_id,
                    CampaignContact.current_step >= step.step_number,
                    CampaignContact.sent_at.isnot(None),
                )
            )
            step_sent_count = step_sent.scalar() or 0

            per_step_stats.append({
                "step_number": step.step_number,
                "subject": step.subject,
                "variant": getattr(step, "variant", None),
                "sent": step_sent_count,
            })

        # Daily activity (last 30 days)
        thirty_days_ago = datetime.now(timezone.utc) - timedelta(days=30)
        daily_activity = await self.get_time_series(
            campaign_id, "sent", thirty_days_ago, datetime.now(timezone.utc), db
        )

        overview = {
            "total_contacts": total,
            "sent": sent,
            "opens": opens,
            "clicks": clicks,
            "replies": replies,
            "bounces": bounces,
            "open_rate": round((opens / sent * 100) if sent > 0 else 0, 2),
            "click_rate": round((clicks / sent * 100) if sent > 0 else 0, 2),
            "reply_rate": round((replies / sent * 100) if sent > 0 else 0, 2),
            "bounce_rate": round((bounces / sent * 100) if sent > 0 else 0, 2),
        }

        return {
            "overview": overview,
            "per_step": per_step_stats,
            "daily_activity": daily_activity,
        }

    async def get_time_series(
        self,
        campaign_id: str,
        metric: str,
        start_date: datetime,
        end_date: datetime,
        db: AsyncSession,
    ) -> List[Dict]:
        """Get time-series data for a campaign metric.

        Args:
            campaign_id: The campaign UUID.
            metric: One of "sent", "opened", "clicked", "replied", "bounced".
            start_date: Start of the date range (UTC).
            end_date: End of the date range (UTC).
            db: Async database session.

        Returns:
            List of {date: str, count: int} dicts ordered by date.
        """
        # Map metric to the timestamp column
        column_map = {
            "sent": CampaignContact.sent_at,
            "opened": CampaignContact.opened_at,
            "clicked": CampaignContact.clicked_at,
            "replied": CampaignContact.replied_at,
        }

        ts_column = column_map.get(metric)
        if not ts_column:
            # For bounces, use a different approach
            if metric == "bounced":
                return await self._get_bounce_time_series(
                    campaign_id, start_date, end_date, db
                )
            return []

        result = await db.execute(
            select(
                func.date(ts_column).label("date"),
                func.count(CampaignContact.id).label("count"),
            )
            .where(
                CampaignContact.campaign_id == campaign_id,
                ts_column >= start_date,
                ts_column <= end_date,
                ts_column.isnot(None),
            )
            .group_by(func.date(ts_column))
            .order_by(func.date(ts_column).asc())
        )

        rows = result.all()

        # Fill in missing dates with zero counts
        series = []
        current = start_date.date()
        end = end_date.date()
        date_counts = {str(row.date): row.count for row in rows}

        while current <= end:
            date_str = str(current)
            series.append({
                "date": date_str,
                "count": date_counts.get(date_str, 0),
            })
            current += timedelta(days=1)

        return series

    async def _get_bounce_time_series(
        self,
        campaign_id: str,
        start_date: datetime,
        end_date: datetime,
        db: AsyncSession,
    ) -> List[Dict]:
        """Get bounce time-series from tracking events."""
        result = await db.execute(
            select(
                func.date(TrackingEvent.created_at).label("date"),
                func.count(TrackingEvent.id).label("count"),
            )
            .join(
                CampaignContact,
                CampaignContact.id == TrackingEvent.campaign_contact_id,
            )
            .where(
                CampaignContact.campaign_id == campaign_id,
                TrackingEvent.event_type == "bounced",
                TrackingEvent.created_at >= start_date,
                TrackingEvent.created_at <= end_date,
            )
            .group_by(func.date(TrackingEvent.created_at))
            .order_by(func.date(TrackingEvent.created_at).asc())
        )

        rows = result.all()
        series = []
        current = start_date.date()
        end = end_date.date()
        date_counts = {str(row.date): row.count for row in rows}

        while current <= end:
            date_str = str(current)
            series.append({
                "date": date_str,
                "count": date_counts.get(date_str, 0),
            })
            current += timedelta(days=1)

        return series

    async def get_best_send_times(self, user_id: str, db: AsyncSession) -> Dict:
        """Analyze the best times to send emails based on open data.

        Groups opens by day of week and hour to produce a heatmap showing
        the most effective sending times.

        Args:
            user_id: The user UUID.
            db: Async database session.

        Returns:
            Dict with heatmap (list of {day, hour, opens}), best_day, best_hour.
        """
        result = await db.execute(
            select(
                extract("dow", TrackingEvent.created_at).label("day_of_week"),
                extract("hour", TrackingEvent.created_at).label("hour"),
                func.count(TrackingEvent.id).label("open_count"),
            )
            .join(
                CampaignContact,
                CampaignContact.id == TrackingEvent.campaign_contact_id,
            )
            .join(Campaign, Campaign.id == CampaignContact.campaign_id)
            .where(
                Campaign.user_id == user_id,
                TrackingEvent.event_type == "opened",
            )
            .group_by("day_of_week", "hour")
            .order_by("day_of_week", "hour")
        )

        rows = result.all()

        # Build heatmap data
        day_names = [
            "Sunday", "Monday", "Tuesday", "Wednesday",
            "Thursday", "Friday", "Saturday",
        ]

        heatmap = []
        best_entry = {"day": 0, "hour": 0, "opens": 0}

        for row in rows:
            day = int(row.day_of_week)
            hour = int(row.hour)
            opens = row.open_count

            heatmap.append({
                "day": day,
                "day_name": day_names[day] if day < len(day_names) else str(day),
                "hour": hour,
                "opens": opens,
            })

            if opens > best_entry["opens"]:
                best_entry = {"day": day, "hour": hour, "opens": opens}

        # Aggregate by day and hour separately for summary
        day_totals: Dict[int, int] = {}
        hour_totals: Dict[int, int] = {}
        for entry in heatmap:
            day_totals[entry["day"]] = day_totals.get(entry["day"], 0) + entry["opens"]
            hour_totals[entry["hour"]] = hour_totals.get(entry["hour"], 0) + entry["opens"]

        best_day = max(day_totals, key=day_totals.get) if day_totals else 2  # Default Tuesday
        best_hour = max(hour_totals, key=hour_totals.get) if hour_totals else 10  # Default 10 AM

        return {
            "heatmap": heatmap,
            "best_day": best_day,
            "best_day_name": day_names[best_day] if best_day < len(day_names) else str(best_day),
            "best_hour": best_hour,
            "total_data_points": sum(e["opens"] for e in heatmap),
        }

    async def get_campaign_comparison(
        self, campaign_ids: List[str], db: AsyncSession
    ) -> List[Dict]:
        """Compare metrics across multiple campaigns.

        Args:
            campaign_ids: List of campaign UUIDs to compare.
            db: Async database session.

        Returns:
            List of dicts with each campaign's name and key metrics.
        """
        comparisons = []

        for cid in campaign_ids:
            # Get campaign name
            campaign_result = await db.execute(
                select(Campaign).where(Campaign.id == cid)
            )
            campaign = campaign_result.scalar_one_or_none()
            if not campaign:
                continue

            # Get counts
            sent_result = await db.execute(
                select(func.count(CampaignContact.id)).where(
                    CampaignContact.campaign_id == cid,
                    CampaignContact.sent_at.isnot(None),
                )
            )
            sent = sent_result.scalar() or 0

            opens_result = await db.execute(
                select(func.count(CampaignContact.id)).where(
                    CampaignContact.campaign_id == cid,
                    CampaignContact.opened_at.isnot(None),
                )
            )
            opens = opens_result.scalar() or 0

            clicks_result = await db.execute(
                select(func.count(CampaignContact.id)).where(
                    CampaignContact.campaign_id == cid,
                    CampaignContact.clicked_at.isnot(None),
                )
            )
            clicks = clicks_result.scalar() or 0

            replies_result = await db.execute(
                select(func.count(CampaignContact.id)).where(
                    CampaignContact.campaign_id == cid,
                    CampaignContact.replied_at.isnot(None),
                )
            )
            replies = replies_result.scalar() or 0

            bounces_result = await db.execute(
                select(func.count(CampaignContact.id)).where(
                    CampaignContact.campaign_id == cid,
                    CampaignContact.status == "bounced",
                )
            )
            bounces = bounces_result.scalar() or 0

            comparisons.append({
                "campaign_id": cid,
                "name": campaign.name,
                "status": campaign.status,
                "sent": sent,
                "opens": opens,
                "clicks": clicks,
                "replies": replies,
                "bounces": bounces,
                "open_rate": round((opens / sent * 100) if sent > 0 else 0, 2),
                "click_rate": round((clicks / sent * 100) if sent > 0 else 0, 2),
                "reply_rate": round((replies / sent * 100) if sent > 0 else 0, 2),
                "bounce_rate": round((bounces / sent * 100) if sent > 0 else 0, 2),
            })

        return comparisons

    async def export_report(
        self, campaign_id: str, format: str, db: AsyncSession
    ) -> bytes:
        """Export a campaign report as CSV.

        Args:
            campaign_id: The campaign UUID.
            format: Export format (currently only "csv" is supported).
            db: Async database session.

        Returns:
            Report file content as bytes.
        """
        # Fetch campaign contacts with their contact details
        result = await db.execute(
            select(CampaignContact, Contact)
            .join(Contact, Contact.id == CampaignContact.contact_id)
            .where(CampaignContact.campaign_id == campaign_id)
            .order_by(CampaignContact.created_at.asc())
        )
        rows = result.all()

        output = io.StringIO()
        writer = csv.writer(output)

        # Header row
        writer.writerow([
            "Email", "First Name", "Last Name", "Company",
            "Status", "Current Step", "Sent At", "Opened At",
            "Clicked At", "Replied At", "Reply Category",
            "Bounced At",
        ])

        for cc, contact in rows:
            writer.writerow([
                contact.email,
                contact.first_name or "",
                contact.last_name or "",
                contact.company or "",
                cc.status or "",
                cc.current_step or "",
                cc.sent_at.isoformat() if cc.sent_at else "",
                cc.opened_at.isoformat() if cc.opened_at else "",
                cc.clicked_at.isoformat() if cc.clicked_at else "",
                cc.replied_at.isoformat() if cc.replied_at else "",
                getattr(cc, "reply_category", "") or "",
                cc.bounced_at.isoformat() if getattr(cc, "bounced_at", None) else "",
            ])

        csv_bytes = output.getvalue().encode("utf-8")
        output.close()
        return csv_bytes
