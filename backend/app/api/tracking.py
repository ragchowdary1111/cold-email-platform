from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services.tracking import TrackingService, TRACKING_PIXEL

router = APIRouter(tags=["tracking"])

tracking_service = TrackingService()


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class BounceWebhook(BaseModel):
    event: str | None = None
    recipient: str | None = None
    # Mailgun bounce payload fields
    message_headers: list | None = None
    severity: str | None = None
    reason: str | None = None


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/t/{tracking_id}.gif")
async def track_open(
    tracking_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Tracking pixel endpoint. Returns a 1x1 transparent GIF and records the open."""
    headers_dict = {
        "User-Agent": request.headers.get("user-agent", ""),
        "X-Forwarded-For": request.headers.get("x-forwarded-for", ""),
        "X-Real-IP": request.headers.get("x-real-ip", ""),
    }

    pixel = await tracking_service.record_open(tracking_id, headers_dict, db)

    return Response(
        content=pixel,
        media_type="image/gif",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


@router.get("/c/{tracking_id}")
async def track_click(
    tracking_id: str,
    url: str = Query(...),
    request: Request = None,
    db: AsyncSession = Depends(get_db),
):
    """Click tracking redirect. Records the click and redirects to the original URL."""
    headers_dict = {
        "User-Agent": request.headers.get("user-agent", "") if request else "",
        "X-Forwarded-For": request.headers.get("x-forwarded-for", "") if request else "",
        "X-Real-IP": request.headers.get("x-real-ip", "") if request else "",
    }

    original_url = await tracking_service.record_click(tracking_id, url, headers_dict, db)
    return RedirectResponse(url=original_url, status_code=status.HTTP_302_FOUND)


@router.post("/api/tracking/bounce")
async def receive_bounce(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Bounce webhook receiver for Mailgun and similar providers.

    Accepts POST data with bounce information and records the event.
    """
    content_type = request.headers.get("content-type", "")

    if "application/json" in content_type:
        data = await request.json()
    else:
        form = await request.form()
        data = dict(form)

    event_type = data.get("event", "")
    recipient = data.get("recipient", "")
    severity = data.get("severity", "permanent")
    reason = data.get("reason", "")

    # Mailgun uses event-data wrapper in newer API
    event_data = data.get("event-data", {})
    if event_data:
        event_type = event_data.get("event", event_type)
        recipient = event_data.get("recipient", recipient)
        severity = event_data.get("severity", severity)
        delivery_status = event_data.get("delivery-status", {})
        reason = delivery_status.get("message", reason)

    if not recipient:
        return {"status": "ignored", "reason": "no recipient"}

    bounce_type = "hard" if severity in ("permanent", "hard") else "soft"

    await tracking_service.record_bounce(recipient, bounce_type, reason or "", db)

    return {"status": "recorded", "recipient": recipient, "bounce_type": bounce_type}
