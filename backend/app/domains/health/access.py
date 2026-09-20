from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.models import User
from app.domains.health.models import HealthProfileAccess

ROLE_ACTIONS = {
    "viewer": {"view"},
    "contributor": {"view", "add"},
    "manager": {"view", "add", "manage_records", "manage_briefs"},
}
PERIOD_ROLE_ACTIONS = {
    "none": set(),
    "viewer": {"view"},
    "contributor": {"view", "add"},
    "manager": {"view", "add", "manage"},
}


async def required_user(db: AsyncSession, user_id: str) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise LookupError("Health profile not found")
    return user


async def active_grant(
    db: AsyncSession, owner_user_id: str, member_user_id: str
) -> HealthProfileAccess | None:
    return (
        await db.execute(
            select(HealthProfileAccess).where(
                HealthProfileAccess.owner_user_id == owner_user_id,
                HealthProfileAccess.member_user_id == member_user_id,
                HealthProfileAccess.status == "active",
                HealthProfileAccess.revoked_at.is_(None),
            )
        )
    ).scalar_one_or_none()


async def resolve_health_profile(
    db: AsyncSession,
    actor_id: str,
    requested_owner_id: str | None,
    required: str,
) -> User:
    owner_id = requested_owner_id or actor_id
    if owner_id == actor_id:
        return await required_user(db, owner_id)
    grant = await active_grant(db, owner_id, actor_id)
    if grant is None or required not in ROLE_ACTIONS[grant.role]:
        raise LookupError("Health profile not found")
    return await required_user(db, owner_id)


async def resolve_period_profile(
    db: AsyncSession, actor_id: str, requested_owner_id: str | None, required: str
) -> User:
    owner = await resolve_health_profile(db, actor_id, requested_owner_id, "view")
    if owner.id != actor_id:
        grant = await active_grant(db, owner.id, actor_id)
        if grant is None or required not in PERIOD_ROLE_ACTIONS[grant.period_role]:
            raise LookupError("Health profile not found")
    return owner


async def invite_health_member(
    db: AsyncSession, owner_user_id: str, member_email: str, role: str, period_role: str = "none"
) -> HealthProfileAccess:
    if role not in ROLE_ACTIONS:
        raise ValueError("Invalid health access role")
    if period_role not in PERIOD_ROLE_ACTIONS:
        raise ValueError("Invalid period access role")
    owner = await required_user(db, owner_user_id)
    member = (await db.execute(select(User).where(User.email == member_email))).scalar_one_or_none()
    if member is None:
        raise LookupError("Health profile member not found")
    if member.id == owner.id:
        raise ValueError("Cannot invite the profile owner")
    grant = (
        await db.execute(
            select(HealthProfileAccess).where(
                HealthProfileAccess.owner_user_id == owner.id,
                HealthProfileAccess.member_user_id == member.id,
            )
        )
    ).scalar_one_or_none()
    if grant is not None and grant.revoked_at is None:
        raise ValueError("Health profile member already invited")
    if grant is None:
        grant = HealthProfileAccess(
            owner_user_id=owner.id,
            member_user_id=member.id,
            role=role,
            period_role=period_role,
            status="pending",
        )
        db.add(grant)
    else:
        grant.role = role
        grant.period_role = period_role
        grant.status = "pending"
        grant.accepted_at = None
        grant.revoked_at = None
        grant.invited_at = datetime.now()
    await db.flush()
    write_effect(EffectResource.health)
    return grant


async def accept_health_invitation(
    db: AsyncSession, member_user_id: str, owner_user_id: str
) -> HealthProfileAccess:
    grant = (
        await db.execute(
            select(HealthProfileAccess).where(
                HealthProfileAccess.owner_user_id == owner_user_id,
                HealthProfileAccess.member_user_id == member_user_id,
                HealthProfileAccess.status == "pending",
                HealthProfileAccess.revoked_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if grant is None:
        raise LookupError("Health invitation not found")
    grant.status = "active"
    grant.accepted_at = datetime.now()
    await db.flush()
    write_effect(EffectResource.health)
    return grant


async def grant_active_health_access(
    db: AsyncSession,
    owner_user_id: str,
    member_user_id: str,
    role: str,
    period_role: str = "none",
) -> HealthProfileAccess:
    member = await required_user(db, member_user_id)
    await invite_health_member(db, owner_user_id, member.email, role, period_role)
    return await accept_health_invitation(db, member.id, owner_user_id)


async def revoke_health_member(db: AsyncSession, owner_user_id: str, member_user_id: str) -> None:
    grant = (
        await db.execute(
            select(HealthProfileAccess).where(
                HealthProfileAccess.owner_user_id == owner_user_id,
                HealthProfileAccess.member_user_id == member_user_id,
                HealthProfileAccess.revoked_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if grant is None:
        raise LookupError("Health profile member not found")
    grant.revoked_at = datetime.now()
    await db.flush()
    write_effect(EffectResource.health)


async def update_health_member_role(
    db: AsyncSession, owner_user_id: str, access_id: str, role: str, period_role: str | None = None
) -> HealthProfileAccess:
    if role not in ROLE_ACTIONS:
        raise ValueError("Invalid health access role")
    grant = await db.get(HealthProfileAccess, access_id)
    if grant is None or grant.owner_user_id != owner_user_id or grant.revoked_at is not None:
        raise LookupError("Health profile member not found")
    grant.role = role
    if period_role is not None:
        if period_role not in PERIOD_ROLE_ACTIONS:
            raise ValueError("Invalid period access role")
        grant.period_role = period_role
    await db.flush()
    write_effect(EffectResource.health)
    return grant


async def set_period_role(
    db: AsyncSession, owner_user_id: str, access_id: str, period_role: str
) -> HealthProfileAccess:
    if period_role not in PERIOD_ROLE_ACTIONS:
        raise ValueError("Invalid period access role")
    grant = await db.get(HealthProfileAccess, access_id)
    if grant is None or grant.owner_user_id != owner_user_id or grant.revoked_at is not None:
        raise LookupError("Health profile member not found")
    grant.period_role = period_role
    await db.flush()
    write_effect(EffectResource.health)
    return grant


async def list_accessible_health_profiles(
    db: AsyncSession, actor_id: str
) -> list[tuple[User, str, str]]:
    grants = list(
        (
            await db.execute(
                select(HealthProfileAccess).where(
                    HealthProfileAccess.member_user_id == actor_id,
                    HealthProfileAccess.status == "active",
                    HealthProfileAccess.revoked_at.is_(None),
                )
            )
        ).scalars()
    )
    profiles = [(await required_user(db, actor_id), "owner", "none")]
    for grant in grants:
        profiles.append(
            (await required_user(db, grant.owner_user_id), grant.role, grant.period_role)
        )
    return profiles
