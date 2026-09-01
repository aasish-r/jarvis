import pytest

from app.core.models import User
from app.domains.health.access import (
    accept_health_invitation,
    grant_active_health_access,
    invite_health_member,
    resolve_health_profile,
    revoke_health_member,
)


async def _register(client, email: str, name: str):
    response = await client.post(
        "/api/auth/register", json={"email": email, "password": "p", "name": name}
    )
    return response.json(), {"Authorization": f"Bearer {response.json()['token']}"}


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


async def test_owner_invites_existing_user_and_member_accepts(client):
    _, owner_headers = await _register(client, "owner@example.com", "Owner")
    _, member_headers = await _register(client, "member@example.com", "Member")

    invite = await client.post(
        "/api/health/access",
        headers=owner_headers,
        json={"email": "member@example.com", "role": "contributor"},
    )

    assert invite.status_code == 201, invite.text
    role_update = await client.patch(
        f"/api/health/access/{invite.json()['id']}",
        headers=owner_headers,
        json={"role": "manager"},
    )
    assert role_update.json()["role"] == "manager"
    accepted = await client.post(
        f"/api/health/access/invitations/{invite.json()['id']}/accept", headers=member_headers
    )
    assert accepted.status_code == 200, accepted.text
    profiles = await client.get("/api/health/profiles", headers=member_headers)
    assert profiles.json() == [
        {"id": profiles.json()[0]["id"], "name": "Member"},
        {"id": invite.json()["owner_user_id"], "name": "Owner"},
    ]


async def test_unknown_invite_returns_generic_submission(client):
    _, owner_headers = await _register(client, "owner@example.com", "Owner")

    response = await client.post(
        "/api/health/access",
        headers=owner_headers,
        json={"email": "missing@example.com", "role": "viewer"},
    )

    assert response.status_code == 201
    assert response.json() == {"status": "accepted"}


async def test_viewer_cannot_write_or_read_after_revocation(client):
    owner, owner_headers = await _register(client, "owner@example.com", "Owner")
    _, viewer_headers = await _register(client, "viewer@example.com", "Viewer")
    invite = await client.post(
        "/api/health/access",
        headers=owner_headers,
        json={"email": "viewer@example.com", "role": "viewer"},
    )
    await client.post(
        f"/api/health/access/invitations/{invite.json()['id']}/accept", headers=viewer_headers
    )

    denied_write = await client.post(
        "/api/health/occurrences",
        headers=viewer_headers,
        params={"profile_user_id": owner["user"]["id"]},
        json={"domain": "physical", "issue_name": "Headache", "start_date": "2026-09-01"},
    )
    assert denied_write.status_code == 404, denied_write.text
    assert (
        await client.delete(f"/api/health/access/{invite.json()['id']}", headers=owner_headers)
    ).status_code == 204
    assert (
        await client.get(
            "/api/health/timeline",
            headers=viewer_headers,
            params={"profile_user_id": owner["user"]["id"]},
        )
    ).status_code == 404
