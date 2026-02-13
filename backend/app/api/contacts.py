import csv
import io
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import get_current_user
from app.database import get_db
from app.models.contact import Contact, ContactList, ContactListMembership
from app.models.user import User

router = APIRouter(prefix="/api/contacts", tags=["contacts"])


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class ContactCreate(BaseModel):
    email: EmailStr
    first_name: str | None = None
    last_name: str | None = None
    company: str | None = None
    title: str | None = None
    phone: str | None = None
    linkedin_url: str | None = None
    website: str | None = None
    location: str | None = None
    custom_fields: dict | None = None
    tags: list[str] | None = None
    source: str | None = None
    list_id: uuid.UUID | None = None


class ContactUpdate(BaseModel):
    email: EmailStr | None = None
    first_name: str | None = None
    last_name: str | None = None
    company: str | None = None
    title: str | None = None
    phone: str | None = None
    linkedin_url: str | None = None
    website: str | None = None
    location: str | None = None
    custom_fields: dict | None = None
    tags: list[str] | None = None
    status: str | None = None
    source: str | None = None


class ContactResponse(BaseModel):
    id: uuid.UUID
    email: str
    first_name: str | None
    last_name: str | None
    company: str | None
    title: str | None
    phone: str | None
    linkedin_url: str | None
    website: str | None
    location: str | None
    custom_fields: dict | None
    tags: list | None
    lead_score: int
    status: str
    source: str | None
    is_verified: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ContactListResponse(BaseModel):
    items: list[ContactResponse]
    total: int
    limit: int
    offset: int


class BulkDeleteRequest(BaseModel):
    ids: list[uuid.UUID]


class TagRequest(BaseModel):
    tags: list[str]


class ImportResponse(BaseModel):
    imported: int
    skipped: int
    errors: list[str]


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("", response_model=ContactListResponse)
async def list_contacts(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str | None = None,
    status_filter: str | None = Query(None, alias="status"),
    tag: str | None = None,
    list_id: uuid.UUID | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    query = select(Contact).where(Contact.user_id == current_user.id)
    count_query = select(func.count(Contact.id)).where(Contact.user_id == current_user.id)

    if search:
        search_filter = or_(
            Contact.email.ilike(f"%{search}%"),
            Contact.first_name.ilike(f"%{search}%"),
            Contact.last_name.ilike(f"%{search}%"),
            Contact.company.ilike(f"%{search}%"),
        )
        query = query.where(search_filter)
        count_query = count_query.where(search_filter)

    if status_filter:
        query = query.where(Contact.status == status_filter)
        count_query = count_query.where(Contact.status == status_filter)

    if tag:
        query = query.where(Contact.tags.op("@>")(f'["{tag}"]'))
        count_query = count_query.where(Contact.tags.op("@>")(f'["{tag}"]'))

    if list_id:
        query = query.join(ContactListMembership, ContactListMembership.contact_id == Contact.id).where(
            ContactListMembership.list_id == list_id
        )
        count_query = count_query.join(ContactListMembership, ContactListMembership.contact_id == Contact.id).where(
            ContactListMembership.list_id == list_id
        )

    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    result = await db.execute(
        query.order_by(Contact.created_at.desc()).limit(limit).offset(offset)
    )
    contacts = result.scalars().all()

    return ContactListResponse(items=contacts, total=total, limit=limit, offset=offset)


@router.post("", response_model=ContactResponse, status_code=status.HTTP_201_CREATED)
async def create_contact(
    body: ContactCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    existing = await db.execute(
        select(Contact).where(Contact.user_id == current_user.id, Contact.email == body.email)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Contact with this email already exists")

    contact = Contact(
        user_id=current_user.id,
        email=body.email,
        first_name=body.first_name,
        last_name=body.last_name,
        company=body.company,
        title=body.title,
        phone=body.phone,
        linkedin_url=body.linkedin_url,
        website=body.website,
        location=body.location,
        custom_fields=body.custom_fields,
        tags=body.tags,
        source=body.source,
    )
    db.add(contact)
    await db.flush()
    await db.refresh(contact)

    if body.list_id:
        list_result = await db.execute(
            select(ContactList).where(ContactList.id == body.list_id, ContactList.user_id == current_user.id)
        )
        contact_list = list_result.scalar_one_or_none()
        if contact_list:
            membership = ContactListMembership(contact_id=contact.id, list_id=contact_list.id)
            db.add(membership)
            contact_list.contact_count = (contact_list.contact_count or 0) + 1
            await db.flush()

    return contact


@router.post("/import", response_model=ImportResponse)
async def import_contacts(
    file: UploadFile = File(...),
    list_id: uuid.UUID | None = None,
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
    field_mapping = {
        "email": "email",
        "email_address": "email",
        "first_name": "first_name",
        "firstname": "first_name",
        "first name": "first_name",
        "last_name": "last_name",
        "lastname": "last_name",
        "last name": "last_name",
        "company": "company",
        "company_name": "company",
        "title": "title",
        "job_title": "title",
        "job title": "title",
        "phone": "phone",
        "phone_number": "phone",
        "linkedin": "linkedin_url",
        "linkedin_url": "linkedin_url",
        "website": "website",
        "location": "location",
        "city": "location",
    }

    imported = 0
    skipped = 0
    errors: list[str] = []

    contact_list = None
    if list_id:
        list_result = await db.execute(
            select(ContactList).where(ContactList.id == list_id, ContactList.user_id == current_user.id)
        )
        contact_list = list_result.scalar_one_or_none()

    for row_num, row in enumerate(reader, start=2):
        normalized = {}
        custom = {}
        for key, value in row.items():
            if key is None:
                continue
            key_lower = key.strip().lower()
            mapped = field_mapping.get(key_lower)
            if mapped:
                normalized[mapped] = (value or "").strip()
            else:
                custom[key.strip()] = (value or "").strip()

        email = normalized.get("email", "").lower().strip()
        if not email or "@" not in email:
            errors.append(f"Row {row_num}: invalid or missing email")
            skipped += 1
            continue

        existing = await db.execute(
            select(Contact).where(Contact.user_id == current_user.id, Contact.email == email)
        )
        if existing.scalar_one_or_none():
            skipped += 1
            continue

        contact = Contact(
            user_id=current_user.id,
            email=email,
            first_name=normalized.get("first_name") or None,
            last_name=normalized.get("last_name") or None,
            company=normalized.get("company") or None,
            title=normalized.get("title") or None,
            phone=normalized.get("phone") or None,
            linkedin_url=normalized.get("linkedin_url") or None,
            website=normalized.get("website") or None,
            location=normalized.get("location") or None,
            custom_fields=custom if custom else None,
            source="csv_import",
        )
        db.add(contact)
        await db.flush()

        if contact_list:
            membership = ContactListMembership(contact_id=contact.id, list_id=contact_list.id)
            db.add(membership)

        imported += 1

    if contact_list and imported > 0:
        contact_list.contact_count = (contact_list.contact_count or 0) + imported
        await db.flush()

    return ImportResponse(imported=imported, skipped=skipped, errors=errors[:50])


@router.get("/export")
async def export_contacts(
    status_filter: str | None = Query(None, alias="status"),
    list_id: uuid.UUID | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    query = select(Contact).where(Contact.user_id == current_user.id)

    if status_filter:
        query = query.where(Contact.status == status_filter)

    if list_id:
        query = query.join(ContactListMembership, ContactListMembership.contact_id == Contact.id).where(
            ContactListMembership.list_id == list_id
        )

    result = await db.execute(query.order_by(Contact.created_at.desc()))
    contacts = result.scalars().all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "email", "first_name", "last_name", "company", "title",
        "phone", "linkedin_url", "website", "location", "status",
        "tags", "lead_score", "source", "created_at",
    ])

    for c in contacts:
        writer.writerow([
            c.email, c.first_name or "", c.last_name or "", c.company or "",
            c.title or "", c.phone or "", c.linkedin_url or "", c.website or "",
            c.location or "", c.status, ",".join(c.tags) if c.tags else "",
            c.lead_score, c.source or "", c.created_at.isoformat() if c.created_at else "",
        ])

    csv_content = output.getvalue()
    output.close()

    return StreamingResponse(
        io.BytesIO(csv_content.encode("utf-8")),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=contacts_export.csv"},
    )


@router.get("/{contact_id}", response_model=ContactResponse)
async def get_contact(
    contact_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Contact).where(Contact.id == contact_id, Contact.user_id == current_user.id)
    )
    contact = result.scalar_one_or_none()
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")
    return contact


@router.put("/{contact_id}", response_model=ContactResponse)
async def update_contact(
    contact_id: uuid.UUID,
    body: ContactUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Contact).where(Contact.id == contact_id, Contact.user_id == current_user.id)
    )
    contact = result.scalar_one_or_none()
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")

    update_data = body.model_dump(exclude_unset=True)

    if "email" in update_data and update_data["email"] != contact.email:
        dup = await db.execute(
            select(Contact).where(
                Contact.user_id == current_user.id,
                Contact.email == update_data["email"],
                Contact.id != contact_id,
            )
        )
        if dup.scalar_one_or_none():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Another contact with this email exists")

    for key, value in update_data.items():
        setattr(contact, key, value)

    await db.flush()
    await db.refresh(contact)
    return contact


@router.delete("/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_contact(
    contact_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Contact).where(Contact.id == contact_id, Contact.user_id == current_user.id)
    )
    contact = result.scalar_one_or_none()
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")
    await db.delete(contact)
    await db.flush()


@router.post("/bulk-delete", status_code=status.HTTP_204_NO_CONTENT)
async def bulk_delete_contacts(
    body: BulkDeleteRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Contact).where(Contact.id.in_(body.ids), Contact.user_id == current_user.id)
    )
    contacts = result.scalars().all()
    for contact in contacts:
        await db.delete(contact)
    await db.flush()


@router.post("/{contact_id}/tags", response_model=ContactResponse)
async def add_tags(
    contact_id: uuid.UUID,
    body: TagRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Contact).where(Contact.id == contact_id, Contact.user_id == current_user.id)
    )
    contact = result.scalar_one_or_none()
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")

    existing_tags = list(contact.tags or [])
    for tag in body.tags:
        if tag not in existing_tags:
            existing_tags.append(tag)
    contact.tags = existing_tags

    await db.flush()
    await db.refresh(contact)
    return contact


@router.delete("/{contact_id}/tags/{tag}", response_model=ContactResponse)
async def remove_tag(
    contact_id: uuid.UUID,
    tag: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Contact).where(Contact.id == contact_id, Contact.user_id == current_user.id)
    )
    contact = result.scalar_one_or_none()
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")

    existing_tags = list(contact.tags or [])
    if tag in existing_tags:
        existing_tags.remove(tag)
    contact.tags = existing_tags

    await db.flush()
    await db.refresh(contact)
    return contact
