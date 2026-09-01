import pytest

from app.core.models import User
from app.domains.health.access import (
    accept_health_invitation,
    grant_active_health_access,
    invite_health_member,
    resolve_health_profile,
    revoke_health_member,
)


@pytest.fixture
async def owner(db):
    user = User(email="owner@example.com", password_hash="x", name="Owner")
    db.add(user)
    await db.flush()
    return user


@pytest.fixture
async def member(db):
    user = User(email="member@example.com", password_hash="x", name="Member")
    db.add(user)
    await db.flush()
    return user


async def test_contributor_resolves_only_after_acceptance(db, owner, member):
    await invite_health_member(db, owner.id, member.email, "contributor")

    with pytest.raises(LookupError):
        await resolve_health_profile(db, member.id, owner.id, "view")

    await accept_health_invitation(db, member.id, owner.id)
    assert (await resolve_health_profile(db, member.id, owner.id, "add")).id == owner.id


async def test_viewer_cannot_add_and_revocation_hides_profile(db, owner, member):
    await grant_active_health_access(db, owner.id, member.id, "viewer")

    with pytest.raises(LookupError):
        await resolve_health_profile(db, member.id, owner.id, "add")

    await revoke_health_member(db, owner.id, member.id)
    with pytest.raises(LookupError):
        await resolve_health_profile(db, member.id, owner.id, "view")


async def test_owner_resolves_their_own_profile(db, owner):
    assert (await resolve_health_profile(db, owner.id, None, "manage_access")).id == owner.id
