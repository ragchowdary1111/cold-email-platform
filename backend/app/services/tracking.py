"""
Email tracking service for opens, clicks, bounces, and campaign analytics.

Handles tracking pixel generation, click redirect URLs, user-agent parsing,
and aggregated campaign statistics.
"""

import base64
import logging
import uuid
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.campaign import Campaign, CampaignContact
from app.models.contact import Contact
from app.models.tracking import TrackingEvent

logger = logging.getLogger(__name__)

# 1x1 transparent GIF pixel (smallest valid GIF89a)
TRACKING_PIXEL: bytes = base64.b64decode(
    "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
)

# Deduplicate window: ignore repeated opens within this many seconds
DEDUP_WINDOW_SECONDS = 60

# Known email client user-agent patterns
_EMAIL_CLIENTS = {
    "Gmail": ["GoogleImageProxy", "Gmail"],
    "Outlook": ["Microsoft Outlook", "Outlook-iOS", "Outlook-Android"],
    "Apple Mail": ["AppleWebKit", "iPhone Mail", "iPad Mail", "Mac OS X"],
    "Yahoo": ["YahooMail", "Yahoo"],
    "Thunderbird": ["Thunderbird"],
    "Samsung": ["SamsungBrowser"],
    "Spark": ["Spark"],
}


class TrackingService:
    """Track email opens, clicks, and bounces with deduplication and analytics."""

    async def create_tracking_id(
        self, campaign_contact_id: str, db: AsyncSession
    ) -> str:
        """Generate a unique tracking ID and persist it.

        Args:
            campaign_contact_id: The CampaignContact this tracking ID is for.
            db: Async database session.

        Returns:
            The generated tracking ID string.
        """
        tracking_id = str(uuid.uuid4())

        event = TrackingEvent(
            id=uuid.uuid4(),
            campaign_contact_id=campaign_contact_id,
            tracking_id=tracking_id,
            event_type="sent",
            created_at=datetime.now(timezone.utc),
        )
        db.add(event)
        await db.commit()

        return tracking_id

    async def record_open(
        self,
        tracking_id: str,
        request_headers: Dict[str, str],
        db: AsyncSession,
    ) -> bytes:
        """Record an email open event and return the tracking pixel.

        Deduplicates opens from the same tracking ID within a short window.

        Args:
            tracking_id: The unique tracking ID embedded in the pixel URL.
            request_headers: HTTP request headers (User-Agent, X-Forwarded-For, etc.).
            db: Async database session.

        Returns:
            The 1x1 GIF tracking pixel bytes.
        """
        # Look up the campaign_contact_id from the sent event
        sent_event = await db.execute(
            select(TrackingEvent).where(
                TrackingEvent.tracking_id == tracking_id,
                TrackingEvent.event_type == "sent",
            )
        )
        sent = sent_event.scalar_one_or_none()
        campaign_contact_id = sent.campaign_contact_id if sent else None

        # Deduplicate: check for recent open with same tracking_id
        dedup_cutoff = datetime.now(timezone.utc) - timedelta(seconds=DEDUP_WINDOW_SECONDS)
        existing = await db.execute(
            select(TrackingEvent).where(
                TrackingEvent.tracking_id == tracking_id,
                TrackingEvent.event_type == "opened",
                TrackingEvent.created_at >= dedup_cutoff,
            )
        )
        if existing.scalar_one_or_none():
            return TRACKING_PIXEL

        # Parse request metadata
        ua_info = self.parse_user_agent(request_headers.get("User-Agent", ""))
        ip_address = (
            request_headers.get("X-Forwarded-For", "").split(",")[0].strip()
            or request_headers.get("X-Real-IP", "")
        )

        event = TrackingEvent(
            id=uuid.uuid4(),
            campaign_contact_id=campaign_contact_id,
            tracking_id=tracking_id,
            event_type="opened",
            ip_address=ip_address or None,
            user_agent=request_headers.get("User-Agent", "")[:500],
            device_type=ua_info.get("device_type"),
            email_client=ua_info.get("email_client"),
            os=ua_info.get("os"),
            created_at=datetime.now(timezone.utc),
        )
        db.add(event)

        # Update CampaignContact opened_at if first open
        if campaign_contact_id:
            await db.execute(
                select(CampaignContact)
                .where(
                    CampaignContact.id == campaign_contact_id,
                    CampaignContact.opened_at.is_(None),
                )
            )
            result = await db.execute(
                select(CampaignContact).where(CampaignContact.id == campaign_contact_id)
            )
            cc = result.scalar_one_or_none()
            if cc and cc.opened_at is None:
                cc.opened_at = datetime.now(timezone.utc)
                cc.status = "opened"

        await db.commit()
        logger.info("Open recorded for tracking_id=%s", tracking_id)

        return TRACKING_PIXEL

    async def record_click(
        self,
        tracking_id: str,
        encoded_url: str,
        request_headers: Dict[str, str],
        db: AsyncSession,
    ) -> str:
        """Record a click event and return the original redirect URL.

        Args:
            tracking_id: The tracking ID from the click URL.
            encoded_url: Base64url-encoded original destination URL.
            request_headers: HTTP request headers.
            db: Async database session.

        Returns:
            The decoded original URL to redirect the user to.
        """
        # Decode original URL
        try:
            original_url = base64.urlsafe_b64decode(encoded_url.encode()).decode("utf-8")
        except Exception:
            logger.warning("Failed to decode click URL: %s", encoded_url)
            original_url = settings.TRACKING_DOMAIN  # Fallback

        # Look up campaign_contact_id
        sent_event = await db.execute(
            select(TrackingEvent).where(
                TrackingEvent.tracking_id == tracking_id,
                TrackingEvent.event_type == "sent",
            )
        )
        sent = sent_event.scalar_one_or_none()
        campaign_contact_id = sent.campaign_contact_id if sent else None

        # Parse metadata
        ua_info = self.parse_user_agent(request_headers.get("User-Agent", ""))
        ip_address = (
            request_headers.get("X-Forwarded-For", "").split(",")[0].strip()
            or request_headers.get("X-Real-IP", "")
        )

        event = TrackingEvent(
            id=uuid.uuid4(),
            campaign_contact_id=campaign_contact_id,
            tracking_id=tracking_id,
            event_type="clicked",
            link_url=original_url[:2000],
            ip_address=ip_address or None,
            user_agent=request_headers.get("User-Agent", "")[:500],
            device_type=ua_info.get("device_type"),
            email_client=ua_info.get("email_client"),
            os=ua_info.get("os"),
            created_at=datetime.now(timezone.utc),
        )
        db.add(event)

        # Update CampaignContact clicked_at if first click
        if campaign_contact_id:
            result = await db.execute(
                select(CampaignContact).where(CampaignContact.id == campaign_contact_id)
            )
            cc = result.scalar_one_or_none()
            if cc:
                if cc.clicked_at is None:
                    cc.clicked_at = datetime.now(timezone.utc)
                if cc.status in ("sent", "opened"):
                    cc.status = "clicked"

        await db.commit()
        logger.info("Click recorded for tracking_id=%s url=%s", tracking_id, original_url[:100])

        return original_url

    async def record_bounce(
        self,
        email: str,
        bounce_type: str,
        error: str,
        db: AsyncSession,
    ) -> None:
        """Record a bounce event and update contact status.

        Args:
            email: The bounced email address.
            bounce_type: "hard" or "soft".
            error: The bounce error message.
            db: Async database session.
        """
        # Find campaign contact(s) by email
        result = await db.execute(
            select(CampaignContact)
            .join(Contact, Contact.id == CampaignContact.contact_id)
            .where(Contact.email == email)
            .order_by(CampaignContact.created_at.desc())
        )
        campaign_contacts = result.scalars().all()

        for cc in campaign_contacts:
            # Only record bounce for most recent active sends
            if cc.status in ("sent", "opened", "clicked"):
                event = TrackingEvent(
                    id=uuid.uuid4(),
                    campaign_contact_id=cc.id,
                    event_type="bounced",
                    bounce_type=bounce_type,
                    error_message=error[:1000] if error else None,
                    created_at=datetime.now(timezone.utc),
                )
                db.add(event)

                cc.status = "bounced"
                cc.bounced_at = datetime.now(timezone.utc)
                break  # Only update the most recent

        # If hard bounce, mark the contact as bounced
        if bounce_type == "hard":
            contact_result = await db.execute(
                select(Contact).where(Contact.email == email)
            )
            contact = contact_result.scalar_one_or_none()
            if contact:
                contact.status = "bounced"

        await db.commit()
        logger.info("Bounce recorded for %s (type=%s)", email, bounce_type)

    def parse_user_agent(self, ua_string: str) -> Dict:
        """Parse a user-agent string for device and email client info.

        Args:
            ua_string: The raw User-Agent header value.

        Returns:
            Dict with device_type, email_client, os, and browser fields.
        """
        result = {
            "device_type": "unknown",
            "email_client": "Other",
            "os": "unknown",
            "browser": "unknown",
        }

        if not ua_string:
            return result

        ua_lower = ua_string.lower()

        # Detect email client
        for client_name, patterns in _EMAIL_CLIENTS.items():
            for pattern in patterns:
                if pattern.lower() in ua_lower:
                    result["email_client"] = client_name
                    break

        # Detect device type
        if any(kw in ua_lower for kw in ["iphone", "android", "mobile", "ipod"]):
            result["device_type"] = "mobile"
        elif any(kw in ua_lower for kw in ["ipad", "tablet"]):
            result["device_type"] = "tablet"
        else:
            result["device_type"] = "desktop"

        # Detect OS
        if "windows" in ua_lower:
            result["os"] = "Windows"
        elif "mac os" in ua_lower or "macintosh" in ua_lower:
            result["os"] = "macOS"
        elif "linux" in ua_lower:
            result["os"] = "Linux"
        elif "android" in ua_lower:
            result["os"] = "Android"
        elif "iphone" in ua_lower or "ipad" in ua_lower:
            result["os"] = "iOS"

        # Detect browser (for webmail opens)
        if "chrome" in ua_lower and "edg" not in ua_lower:
            result["browser"] = "Chrome"
        elif "firefox" in ua_lower:
            result["browser"] = "Firefox"
        elif "safari" in ua_lower and "chrome" not in ua_lower:
            result["browser"] = "Safari"
        elif "edg" in ua_lower:
            result["browser"] = "Edge"

        return result

    async def get_campaign_stats(self, campaign_id: str, db: AsyncSession) -> Dict:
        """Aggregate tracking statistics for a campaign.

        Args:
            campaign_id: The campaign UUID.
            db: Async database session.

        Returns:
            Dict with total, sent, unique_opens, unique_clicks, replies,
            bounces, and calculated rates.
        """
        # Get all campaign contacts
        total_result = await db.execute(
            select(func.count(CampaignContact.id)).where(
                CampaignContact.campaign_id == campaign_id
            )
        )
        total = total_result.scalar() or 0

        # Sent count
        sent_result = await db.execute(
            select(func.count(CampaignContact.id)).where(
                CampaignContact.campaign_id == campaign_id,
                CampaignContact.status != "pending",
            )
        )
        sent = sent_result.scalar() or 0

        # Unique opens
        opens_result = await db.execute(
            select(func.count(CampaignContact.id)).where(
                CampaignContact.campaign_id == campaign_id,
                CampaignContact.opened_at.isnot(None),
            )
        )
        unique_opens = opens_result.scalar() or 0

        # Unique clicks
        clicks_result = await db.execute(
            select(func.count(CampaignContact.id)).where(
                CampaignContact.campaign_id == campaign_id,
                CampaignContact.clicked_at.isnot(None),
            )
        )
        unique_clicks = clicks_result.scalar() or 0

        # Replies
        replies_result = await db.execute(
            select(func.count(CampaignContact.id)).where(
                CampaignContact.campaign_id == campaign_id,
                CampaignContact.replied_at.isnot(None),
            )
        )
        replies = replies_result.scalar() or 0

        # Bounces
        bounces_result = await db.execute(
            select(func.count(CampaignContact.id)).where(
                CampaignContact.campaign_id == campaign_id,
                CampaignContact.status == "bounced",
            )
        )
        bounces = bounces_result.scalar() or 0

        # Calculate rates (avoid division by zero)
        open_rate = (unique_opens / sent * 100) if sent > 0 else 0.0
        click_rate = (unique_clicks / sent * 100) if sent > 0 else 0.0
        reply_rate = (replies / sent * 100) if sent > 0 else 0.0
        bounce_rate = (bounces / sent * 100) if sent > 0 else 0.0

        return {
            "campaign_id": campaign_id,
            "total_contacts": total,
            "sent": sent,
            "unique_opens": unique_opens,
            "unique_clicks": unique_clicks,
            "replies": replies,
            "bounces": bounces,
            "open_rate": round(open_rate, 2),
            "click_rate": round(click_rate, 2),
            "reply_rate": round(reply_rate, 2),
            "bounce_rate": round(bounce_rate, 2),
        }
