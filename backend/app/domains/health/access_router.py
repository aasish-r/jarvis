from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.health.access import (
    accept_health_invitation,
    invite_health_member,
    list_accessible_health_profiles,
    revoke_health_member,
    update_health_member_role,
)
from app.domains.health.models import HealthProfileAccess
from app.domains.health.schemas import HealthAccessResponse, HealthProfileSummary

router = APIRouter(prefix="/api/health", tags=["health"])


class HealthAccessInvite(BaseModel):
    email: str
    role: Literal["viewer", "contributor", "manager"]
    period_role: Literal["none", "viewer", "contributor", "manager"] = "none"


class HealthAccessRoleUpdate(BaseModel):
    role: Literal["viewer", "contributor", "manager"]
    period_role: Literal["none", "viewer", "contributor", "manager"] = "none"


class HealthAccessSubmission(BaseModel):
    status: Literal["accepted"]


def not_found(detail: str = "Not found"):
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


async def access_response(db: AsyncSession, grant: HealthProfileAccess) -> HealthAccessResponse:
    owner = await db.get(User, grant.owner_user_id)
    member = await db.get(User, grant.member_user_id)
    return HealthAccessResponse(
        id=grant.id,
        owner_user_id=grant.owner_user_id,
        member_user_id=grant.member_user_id,
        owner_name=owner.name,
        member_name=member.name,
        role=grant.role,
        period_role=grant.period_role,
        status=grant.status,
        invited_at=grant.invited_at,
        accepted_at=grant.accepted_at,
        revoked_at=grant.revoked_at,
    )


@router.get("/access", response_model=list[HealthAccessResponse])
async def list_health_access_route(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    grants = list(
        (
            await db.execute(
                select(HealthProfileAccess).where(
                    HealthProfileAccess.owner_user_id == current_user.id,
                    HealthProfileAccess.revoked_at.is_(None),
                )
            )
        ).scalars()
    )
    return [await access_response(db, grant) for grant in grants]


@router.post(
    "/access",
    response_model=HealthAccessResponse | HealthAccessSubmission,
    status_code=status.HTTP_201_CREATED,
)
async def invite_health_access_route(
    payload: HealthAccessInvite,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        grant = await invite_health_member(
            db, current_user.id, payload.email, payload.role, payload.period_role
        )
        return await access_response(db, grant)
    except LookupError:
        # Keep unknown accounts indistinguishable from successful invite submissions.
        return HealthAccessSubmission(status="accepted")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


@router.patch("/access/{access_id}", response_model=HealthAccessResponse)
async def update_health_access_route(
    access_id: str,
    payload: HealthAccessRoleUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        grant = await update_health_member_role(
            db,
            current_user.id,
            access_id,
            payload.role,
            payload.period_role if "period_role" in payload.model_fields_set else None,
        )
        return await access_response(db, grant)
    except LookupError:
        not_found("Health profile member not found")


@router.delete("/access/{access_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_health_access_route(
    access_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    grant = await db.get(HealthProfileAccess, access_id)
    if grant is None or grant.owner_user_id != current_user.id:
        not_found("Health profile member not found")
    try:
        await revoke_health_member(db, current_user.id, grant.member_user_id)
    except LookupError:
        not_found("Health profile member not found")


@router.get("/access/invitations", response_model=list[HealthAccessResponse])
async def list_health_invitations_route(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    grants = list(
        (
            await db.execute(
                select(HealthProfileAccess).where(
                    HealthProfileAccess.member_user_id == current_user.id,
                    HealthProfileAccess.status == "pending",
                    HealthProfileAccess.revoked_at.is_(None),
                )
            )
        ).scalars()
    )
    return [await access_response(db, grant) for grant in grants]


@router.post("/access/invitations/{access_id}/accept", response_model=HealthAccessResponse)
async def accept_health_invitation_route(
    access_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    grant = await db.get(HealthProfileAccess, access_id)
    if grant is None:
        not_found("Health invitation not found")
    try:
        accepted = await accept_health_invitation(db, current_user.id, grant.owner_user_id)
        return await access_response(db, accepted)
    except LookupError:
        not_found("Health invitation not found")


@router.get("/profiles", response_model=list[HealthProfileSummary])
async def list_health_profiles_route(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    profiles = await list_accessible_health_profiles(db, current_user.id)
    return [
        HealthProfileSummary(id=user.id, name=user.name, role=role, period_role=period_role)
        for user, role, period_role in profiles
    ]
