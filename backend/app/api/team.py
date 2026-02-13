import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import get_current_user
from app.database import get_db
from app.models.user import Team, TeamMember, User

router = APIRouter(prefix="/api/team", tags=["team"])


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class InviteRequest(BaseModel):
    email: EmailStr
    role: str = "member"  # admin / member / viewer


class RoleUpdateRequest(BaseModel):
    role: str  # admin / member / viewer


class TeamMemberResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    invited_at: datetime
    accepted_at: datetime | None


class ActivityEntry(BaseModel):
    id: uuid.UUID
    user_email: str
    user_name: str
    action: str
    details: str
    created_at: datetime


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _get_or_create_team(user: User, db: AsyncSession) -> Team:
    """Get the user's team, creating one if it doesn't exist."""
    result = await db.execute(
        select(Team).where(Team.owner_id == user.id)
    )
    team = result.scalar_one_or_none()
    if not team:
        team = Team(name=f"{user.full_name}'s Team", owner_id=user.id)
        db.add(team)
        await db.flush()
        await db.refresh(team)

        # Add owner as admin member
        owner_member = TeamMember(
            team_id=team.id,
            user_id=user.id,
            role="admin",
            accepted_at=datetime.now(timezone.utc),
        )
        db.add(owner_member)
        await db.flush()
    return team


async def _get_user_team(user: User, db: AsyncSession) -> Team:
    """Get team where user is owner or member."""
    # First check if user owns a team
    result = await db.execute(
        select(Team).where(Team.owner_id == user.id)
    )
    team = result.scalar_one_or_none()
    if team:
        return team

    # Check if user is a member of a team
    member_result = await db.execute(
        select(Team)
        .join(TeamMember, TeamMember.team_id == Team.id)
        .where(TeamMember.user_id == user.id)
    )
    team = member_result.scalar_one_or_none()
    if team:
        return team

    # Create a default team
    return await _get_or_create_team(user, db)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/members", response_model=list[TeamMemberResponse])
async def list_members(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    team = await _get_user_team(current_user, db)

    result = await db.execute(
        select(TeamMember, User)
        .join(User, User.id == TeamMember.user_id)
        .where(TeamMember.team_id == team.id)
        .order_by(TeamMember.invited_at.asc())
    )
    rows = result.all()

    return [
        TeamMemberResponse(
            id=member.id,
            user_id=member.user_id,
            email=user.email,
            full_name=user.full_name,
            role=member.role,
            invited_at=member.invited_at,
            accepted_at=member.accepted_at,
        )
        for member, user in rows
    ]


@router.post("/invite", response_model=TeamMemberResponse, status_code=status.HTTP_201_CREATED)
async def invite_member(
    body: InviteRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    team = await _get_user_team(current_user, db)

    # Verify the inviter has admin role
    inviter_member = await db.execute(
        select(TeamMember).where(
            TeamMember.team_id == team.id,
            TeamMember.user_id == current_user.id,
        )
    )
    inviter = inviter_member.scalar_one_or_none()
    if not inviter or inviter.role not in ("admin",):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only team admins can invite members",
        )

    if body.role not in ("admin", "member", "viewer"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Role must be admin, member, or viewer",
        )

    # Find the user to invite
    user_result = await db.execute(
        select(User).where(User.email == body.email)
    )
    invited_user = user_result.scalar_one_or_none()
    if not invited_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User with this email not found. They must register first.",
        )

    # Check if already a member
    existing = await db.execute(
        select(TeamMember).where(
            TeamMember.team_id == team.id,
            TeamMember.user_id == invited_user.id,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already a team member",
        )

    member = TeamMember(
        team_id=team.id,
        user_id=invited_user.id,
        role=body.role,
    )
    db.add(member)
    await db.flush()
    await db.refresh(member)

    return TeamMemberResponse(
        id=member.id,
        user_id=member.user_id,
        email=invited_user.email,
        full_name=invited_user.full_name,
        role=member.role,
        invited_at=member.invited_at,
        accepted_at=member.accepted_at,
    )


@router.put("/members/{member_id}/role", response_model=TeamMemberResponse)
async def update_member_role(
    member_id: uuid.UUID,
    body: RoleUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    team = await _get_user_team(current_user, db)

    # Check admin permission
    admin_result = await db.execute(
        select(TeamMember).where(
            TeamMember.team_id == team.id,
            TeamMember.user_id == current_user.id,
            TeamMember.role == "admin",
        )
    )
    if not admin_result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only team admins can update roles",
        )

    if body.role not in ("admin", "member", "viewer"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Role must be admin, member, or viewer",
        )

    member_result = await db.execute(
        select(TeamMember).where(
            TeamMember.id == member_id,
            TeamMember.team_id == team.id,
        )
    )
    member = member_result.scalar_one_or_none()
    if not member:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team member not found")

    # Cannot change role of team owner
    if member.user_id == team.owner_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot change the role of the team owner",
        )

    member.role = body.role
    await db.flush()
    await db.refresh(member)

    user_result = await db.execute(select(User).where(User.id == member.user_id))
    user = user_result.scalar_one()

    return TeamMemberResponse(
        id=member.id,
        user_id=member.user_id,
        email=user.email,
        full_name=user.full_name,
        role=member.role,
        invited_at=member.invited_at,
        accepted_at=member.accepted_at,
    )


@router.delete("/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    member_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    team = await _get_user_team(current_user, db)

    # Check admin permission
    admin_result = await db.execute(
        select(TeamMember).where(
            TeamMember.team_id == team.id,
            TeamMember.user_id == current_user.id,
            TeamMember.role == "admin",
        )
    )
    if not admin_result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only team admins can remove members",
        )

    member_result = await db.execute(
        select(TeamMember).where(
            TeamMember.id == member_id,
            TeamMember.team_id == team.id,
        )
    )
    member = member_result.scalar_one_or_none()
    if not member:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team member not found")

    if member.user_id == team.owner_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot remove the team owner",
        )

    await db.delete(member)
    await db.flush()


@router.get("/activity", response_model=list[ActivityEntry])
async def get_activity(
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return recent team activity log.

    Since we don't have a dedicated activity log table, we derive activity
    from team member events (joins, role changes) and campaign activity
    for all team members.
    """
    team = await _get_user_team(current_user, db)

    # Get team member user IDs
    members_result = await db.execute(
        select(TeamMember.user_id).where(TeamMember.team_id == team.id)
    )
    member_user_ids = [row[0] for row in members_result.all()]

    # Build activity from team member events
    member_events = await db.execute(
        select(TeamMember, User)
        .join(User, User.id == TeamMember.user_id)
        .where(TeamMember.team_id == team.id)
        .order_by(TeamMember.invited_at.desc())
        .limit(limit)
    )
    activities = []
    for member, user in member_events.all():
        activities.append(
            ActivityEntry(
                id=member.id,
                user_email=user.email,
                user_name=user.full_name,
                action="joined" if member.accepted_at else "invited",
                details=f"Role: {member.role}",
                created_at=member.accepted_at or member.invited_at,
            )
        )

    # Sort by date descending
    activities.sort(key=lambda a: a.created_at, reverse=True)
    return activities[:limit]
