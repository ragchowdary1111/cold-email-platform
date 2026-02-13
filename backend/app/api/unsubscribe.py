import csv
import io
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import get_current_user
from app.config import settings
from app.database import get_db
from app.models.campaign import CampaignContact
from app.models.contact import Contact
from app.models.unsubscribe import UnsubscribeEntry
from app.models.user import User

router = APIRouter(tags=["unsubscribe"])


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class UnsubscribeCreate(BaseModel):
    email: EmailStr
    reason: str | None = None


class UnsubscribeResponse(BaseModel):
    id: uuid.UUID
    email: str
    reason: str | None
    campaign_id: uuid.UUID | None
    source: str
    created_at: datetime

    model_config = {"from_attributes": True}


class UnsubscribeListResponse(BaseModel):
    items: list[UnsubscribeResponse]
    total: int


class ImportSuppressionResponse(BaseModel):
    imported: int
    skipped: int


# ---------------------------------------------------------------------------
# Public unsubscribe routes (no auth required)
# ---------------------------------------------------------------------------

UNSUBSCRIBE_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Unsubscribe</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            max-width: 500px;
            margin: 60px auto;
            padding: 20px;
            text-align: center;
            color: #333;
        }}
        h1 {{ font-size: 24px; margin-bottom: 16px; }}
        p {{ color: #666; line-height: 1.6; }}
        .btn {{
            display: inline-block;
            padding: 12px 32px;
            background: #dc3545;
            color: white;
            border: none;
            border-radius: 6px;
            font-size: 16px;
            cursor: pointer;
            text-decoration: none;
            margin-top: 20px;
        }}
        .btn:hover {{ background: #c82333; }}
        .success {{ color: #28a745; }}
        form {{ margin-top: 20px; }}
        textarea {{
            width: 100%;
            padding: 8px;
            border: 1px solid #ddd;
            border-radius: 4px;
            margin-top: 12px;
            resize: vertical;
        }}
    </style>
</head>
<body>
    <h1>Unsubscribe</h1>
    <p>We're sorry to see you go. Click the button below to unsubscribe from future emails.</p>
    <form method="POST">
        <textarea name="reason" rows="3" placeholder="Reason for unsubscribing (optional)"></textarea>
        <br>
        <button type="submit" class="btn">Unsubscribe</button>
    </form>
</body>
</html>
"""

UNSUBSCRIBE_SUCCESS_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Unsubscribed</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            max-width: 500px;
            margin: 60px auto;
            padding: 20px;
            text-align: center;
            color: #333;
        }}
        h1 {{ font-size: 24px; margin-bottom: 16px; color: #28a745; }}
        p {{ color: #666; line-height: 1.6; }}
    </style>
</head>
<body>
    <h1>Successfully Unsubscribed</h1>
    <p>You have been removed from our mailing list. You will no longer receive emails from us.</p>
</body>
</html>
"""


@router.get("/unsubscribe/{token}", response_class=HTMLResponse)
async def unsubscribe_page(token: str):
    """Render the unsubscribe form page."""
    return HTMLResponse(content=UNSUBSCRIBE_HTML)


@router.post("/unsubscribe/{token}", response_class=HTMLResponse)
async def process_unsubscribe(
    token: str,
    db: AsyncSession = Depends(get_db),
):
    """Process the unsubscribe request.

    The token is the campaign_contact_id. We look up the contact,
    add them to the suppression list, and update their status.
    """
    # Try to find the campaign contact by ID
    try:
        cc_id = uuid.UUID(token)
    except ValueError:
        return HTMLResponse(content=UNSUBSCRIBE_SUCCESS_HTML)

    result = await db.execute(
        select(CampaignContact).where(CampaignContact.id == cc_id)
    )
    cc = result.scalar_one_or_none()

    if cc:
        # Get the contact email
        contact_result = await db.execute(
            select(Contact).where(Contact.id == cc.contact_id)
        )
        contact = contact_result.scalar_one_or_none()

        if contact:
            # Get the campaign's user_id for the suppression entry
            from app.models.campaign import Campaign
            campaign_result = await db.execute(
                select(Campaign).where(Campaign.id == cc.campaign_id)
            )
            campaign = campaign_result.scalar_one_or_none()
            user_id = campaign.user_id if campaign else contact.user_id

            # Check if already in suppression list
            existing = await db.execute(
                select(UnsubscribeEntry).where(
                    UnsubscribeEntry.user_id == user_id,
                    UnsubscribeEntry.email == contact.email,
                )
            )
            if not existing.scalar_one_or_none():
                entry = UnsubscribeEntry(
                    user_id=user_id,
                    email=contact.email,
                    campaign_id=cc.campaign_id,
                    source="link",
                )
                db.add(entry)

            # Update contact status
            contact.status = "unsubscribed"

            # Stop the campaign for this contact
            cc.status = "unsubscribed"

    await db.flush()
    return HTMLResponse(content=UNSUBSCRIBE_SUCCESS_HTML)


# ---------------------------------------------------------------------------
# Authenticated API routes for managing suppression list
# ---------------------------------------------------------------------------

@router.get("/api/unsubscribe", response_model=UnsubscribeListResponse)
async def list_suppression(
    search: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    query = select(UnsubscribeEntry).where(UnsubscribeEntry.user_id == current_user.id)
    count_query = select(func.count(UnsubscribeEntry.id)).where(
        UnsubscribeEntry.user_id == current_user.id
    )

    if search:
        query = query.where(UnsubscribeEntry.email.ilike(f"%{search}%"))
        count_query = count_query.where(UnsubscribeEntry.email.ilike(f"%{search}%"))

    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    result = await db.execute(
        query.order_by(UnsubscribeEntry.created_at.desc()).limit(limit).offset(offset)
    )
    items = result.scalars().all()

    return UnsubscribeListResponse(items=items, total=total)


@router.post("/api/unsubscribe", response_model=UnsubscribeResponse, status_code=status.HTTP_201_CREATED)
async def add_to_suppression(
    body: UnsubscribeCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    existing = await db.execute(
        select(UnsubscribeEntry).where(
            UnsubscribeEntry.user_id == current_user.id,
            UnsubscribeEntry.email == body.email,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already in suppression list")

    entry = UnsubscribeEntry(
        user_id=current_user.id,
        email=body.email,
        reason=body.reason,
        source="manual",
    )
    db.add(entry)
    await db.flush()
    await db.refresh(entry)
    return entry


@router.delete("/api/unsubscribe/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_from_suppression(
    entry_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(UnsubscribeEntry).where(
            UnsubscribeEntry.id == entry_id,
            UnsubscribeEntry.user_id == current_user.id,
        )
    )
    entry = result.scalar_one_or_none()
    if not entry:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suppression entry not found")
    await db.delete(entry)
    await db.flush()


@router.post("/api/unsubscribe/import", response_model=ImportSuppressionResponse)
async def import_suppression_list(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not file.filename or not file.filename.endswith(".csv"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only CSV files are supported")

    content = await file.read()
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")

    reader = csv.DictReader(io.StringIO(text))

    imported = 0
    skipped = 0

    for row in reader:
        email = None
        for key in row:
            if key and key.strip().lower() in ("email", "email_address", "address"):
                email = (row[key] or "").strip().lower()
                break

        if not email:
            # Try first column
            first_val = next(iter(row.values()), None)
            if first_val and "@" in first_val:
                email = first_val.strip().lower()

        if not email or "@" not in email:
            skipped += 1
            continue

        existing = await db.execute(
            select(UnsubscribeEntry).where(
                UnsubscribeEntry.user_id == current_user.id,
                UnsubscribeEntry.email == email,
            )
        )
        if existing.scalar_one_or_none():
            skipped += 1
            continue

        entry = UnsubscribeEntry(
            user_id=current_user.id,
            email=email,
            source="csv_import",
        )
        db.add(entry)
        imported += 1

    await db.flush()
    return ImportSuppressionResponse(imported=imported, skipped=skipped)
