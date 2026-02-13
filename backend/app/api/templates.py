import re
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import get_current_user
from app.database import get_db
from app.models.template import EmailTemplate
from app.models.user import User

router = APIRouter(prefix="/api/templates", tags=["templates"])


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class TemplateCreate(BaseModel):
    name: str
    subject: str | None = None
    body_html: str | None = None
    body_text: str | None = None
    category: str | None = None
    tags: list[str] | None = None
    is_shared: bool = False


class TemplateUpdate(BaseModel):
    name: str | None = None
    subject: str | None = None
    body_html: str | None = None
    body_text: str | None = None
    category: str | None = None
    tags: list[str] | None = None
    is_shared: bool | None = None


class TemplateResponse(BaseModel):
    id: uuid.UUID
    name: str
    subject: str | None
    body_html: str | None
    body_text: str | None
    category: str | None
    tags: list | None
    variables: list | None
    is_shared: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TemplateListResponse(BaseModel):
    items: list[TemplateResponse]
    total: int


class PreviewRequest(BaseModel):
    sample_data: dict[str, str] = {}


class PreviewResponse(BaseModel):
    subject: str
    body_html: str
    body_text: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def extract_variables(text: str) -> list[str]:
    """Extract {{variable}} and {{variable|fallback}} patterns from text."""
    if not text:
        return []
    pattern = r"\{\{(\w+)(?:\|[^}]*)?\}\}"
    return list(set(re.findall(pattern, text)))


def render_template(text: str, variables: dict[str, str]) -> str:
    """Replace {{variable}} and {{variable|fallback}} with values."""
    if not text:
        return text

    def replace_var(match: re.Match) -> str:
        var_name = match.group(1)
        fallback = match.group(2)
        value = variables.get(var_name)
        if value:
            return value
        if fallback is not None:
            return fallback
        return match.group(0)

    pattern = r"\{\{(\w+)(?:\|([^}]*))?\}\}"
    return re.sub(pattern, replace_var, text)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("", response_model=TemplateListResponse)
async def list_templates(
    search: str | None = None,
    category: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    query = select(EmailTemplate).where(
        or_(
            EmailTemplate.user_id == current_user.id,
            EmailTemplate.is_shared.is_(True),
        )
    )
    count_query = select(func.count(EmailTemplate.id)).where(
        or_(
            EmailTemplate.user_id == current_user.id,
            EmailTemplate.is_shared.is_(True),
        )
    )

    if search:
        search_filter = or_(
            EmailTemplate.name.ilike(f"%{search}%"),
            EmailTemplate.subject.ilike(f"%{search}%"),
        )
        query = query.where(search_filter)
        count_query = count_query.where(search_filter)

    if category:
        query = query.where(EmailTemplate.category == category)
        count_query = count_query.where(EmailTemplate.category == category)

    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    result = await db.execute(
        query.order_by(EmailTemplate.updated_at.desc()).limit(limit).offset(offset)
    )
    return TemplateListResponse(items=result.scalars().all(), total=total)


@router.post("", response_model=TemplateResponse, status_code=status.HTTP_201_CREATED)
async def create_template(
    body: TemplateCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    variables = set()
    variables.update(extract_variables(body.subject or ""))
    variables.update(extract_variables(body.body_html or ""))
    variables.update(extract_variables(body.body_text or ""))

    template = EmailTemplate(
        user_id=current_user.id,
        name=body.name,
        subject=body.subject,
        body_html=body.body_html,
        body_text=body.body_text,
        category=body.category,
        tags=body.tags,
        is_shared=body.is_shared,
        variables=sorted(variables) if variables else None,
    )
    db.add(template)
    await db.flush()
    await db.refresh(template)
    return template


@router.get("/{template_id}", response_model=TemplateResponse)
async def get_template(
    template_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EmailTemplate).where(
            EmailTemplate.id == template_id,
            or_(
                EmailTemplate.user_id == current_user.id,
                EmailTemplate.is_shared.is_(True),
            ),
        )
    )
    template = result.scalar_one_or_none()
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    return template


@router.put("/{template_id}", response_model=TemplateResponse)
async def update_template(
    template_id: uuid.UUID,
    body: TemplateUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EmailTemplate).where(
            EmailTemplate.id == template_id,
            EmailTemplate.user_id == current_user.id,
        )
    )
    template = result.scalar_one_or_none()
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")

    update_data = body.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(template, key, value)

    # Re-extract variables
    variables = set()
    variables.update(extract_variables(template.subject or ""))
    variables.update(extract_variables(template.body_html or ""))
    variables.update(extract_variables(template.body_text or ""))
    template.variables = sorted(variables) if variables else None

    await db.flush()
    await db.refresh(template)
    return template


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_template(
    template_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EmailTemplate).where(
            EmailTemplate.id == template_id,
            EmailTemplate.user_id == current_user.id,
        )
    )
    template = result.scalar_one_or_none()
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    await db.delete(template)
    await db.flush()


@router.post("/{template_id}/preview", response_model=PreviewResponse)
async def preview_template(
    template_id: uuid.UUID,
    body: PreviewRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EmailTemplate).where(
            EmailTemplate.id == template_id,
            or_(
                EmailTemplate.user_id == current_user.id,
                EmailTemplate.is_shared.is_(True),
            ),
        )
    )
    template = result.scalar_one_or_none()
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")

    sample = {
        "firstName": "John",
        "lastName": "Doe",
        "email": "john@example.com",
        "company": "Acme Inc",
        "title": "CEO",
        **body.sample_data,
    }

    return PreviewResponse(
        subject=render_template(template.subject or "", sample),
        body_html=render_template(template.body_html or "", sample),
        body_text=render_template(template.body_text or "", sample),
    )
