from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, EmailStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import get_current_user
from app.database import get_db
from app.models.user import User
from app.services.email_validator import EmailValidator

router = APIRouter(prefix="/api/validate", tags=["validation"])

validator = EmailValidator()


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class ValidateEmailRequest(BaseModel):
    email: EmailStr


class ValidateEmailResponse(BaseModel):
    valid: bool
    email: str
    checks: dict
    score: float
    reason: str


class BulkValidateRequest(BaseModel):
    emails: list[EmailStr]


class BulkValidateResponse(BaseModel):
    results: list[ValidateEmailResponse]
    total: int
    valid_count: int
    invalid_count: int


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post("/email", response_model=ValidateEmailResponse)
async def validate_single_email(
    body: ValidateEmailRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await validator.validate_email(body.email)
    return ValidateEmailResponse(**result)


@router.post("/bulk", response_model=BulkValidateResponse)
async def validate_bulk_emails(
    body: BulkValidateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if len(body.emails) > 500:
        from fastapi import HTTPException
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maximum 500 emails per batch",
        )

    results = await validator.bulk_validate(body.emails)
    validated = [ValidateEmailResponse(**r) for r in results]

    valid_count = sum(1 for r in validated if r.valid)
    invalid_count = len(validated) - valid_count

    return BulkValidateResponse(
        results=validated,
        total=len(validated),
        valid_count=valid_count,
        invalid_count=invalid_count,
    )
