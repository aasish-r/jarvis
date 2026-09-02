import pytest

from app.core.models import User
from app.domains.health.access import (
    accept_health_invitation,
    grant_active_health_access,
    invite_health_member,
    resolve_health_profile,
    resolve_period_profile,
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


async def test_period_role_defaults_to_none_and_denies_shared_view(db, owner, member):
    grant = await grant_active_health_access(db, owner.id, member.id, "manager")
    assert grant.period_role == "none"
    with pytest.raises(LookupError):
        await resolve_period_profile(db, member.id, owner.id, "view")


async def test_period_role_matrix(db, owner, member):
    from app.domains.health.access import set_period_role

    grant = await grant_active_health_access(db, owner.id, member.id, "viewer")
    for role, allowed in {
        "viewer": {"view"},
        "contributor": {"view", "add"},
        "manager": {"view", "add", "manage"},
    }.items():
        await set_period_role(db, owner.id, grant.id, role)
        for action in {"view", "add", "manage"}:
            if action in allowed:
                assert (
                    await resolve_period_profile(db, member.id, owner.id, action)
                ).id == owner.id
            else:
                with pytest.raises(LookupError):
                    await resolve_period_profile(db, member.id, owner.id, action)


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
        {"id": profiles.json()[0]["id"], "name": "Member", "role": "owner", "period_role": "none"},
        {
            "id": invite.json()["owner_user_id"],
            "name": "Owner",
            "role": "manager",
            "period_role": "none",
        },
    ]
    access = await client.get("/api/health/access", headers=owner_headers)
    assert access.json()[0]["member_name"] == "Member"


async def test_access_profile_reports_contributor_role_and_owner_name(client):
    owner, owner_headers = await _register(client, "owner@example.com", "Owner")
    _, member_headers = await _register(client, "member@example.com", "Member")
    invite = await client.post(
        "/api/health/access",
        headers=owner_headers,
        json={"email": "member@example.com", "role": "contributor"},
    )
    pending = await client.get("/api/health/access/invitations", headers=member_headers)
    assert pending.json()[0]["owner_name"] == "Owner"
    await client.post(
        f"/api/health/access/invitations/{invite.json()['id']}/accept", headers=member_headers
    )

    profiles = await client.get("/api/health/profiles", headers=member_headers)
    assert profiles.json()[1] == {
        "id": owner["user"]["id"],
        "name": "Owner",
        "role": "contributor",
        "period_role": "none",
    }


async def test_period_role_is_exposed_and_updated_over_access_api(client):
    _, owner_headers = await _register(client, "owner@example.com", "Owner")
    _, member_headers = await _register(client, "member@example.com", "Member")
    invite = await client.post(
        "/api/health/access",
        headers=owner_headers,
        json={"email": "member@example.com", "role": "manager"},
    )
    assert invite.json()["period_role"] == "none"
    updated = await client.patch(
        f"/api/health/access/{invite.json()['id']}",
        headers=owner_headers,
        json={"role": "manager", "period_role": "contributor"},
    )
    assert updated.json()["period_role"] == "contributor"
    await client.post(
        f"/api/health/access/invitations/{invite.json()['id']}/accept", headers=member_headers
    )
    profiles = await client.get("/api/health/profiles", headers=member_headers)
    assert profiles.json()[1]["period_role"] == "contributor"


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


async def test_shared_health_hides_excluded_occurrence_and_brief_data(client, db):
    from datetime import date

    from app.domains.comments.service import create_telegram_attachment
    from app.domains.health.attachments import claim_attachments
    from app.domains.health.models import HealthOccurrence
    from app.domains.health.periods import upsert_bleed_day
    from app.domains.health.schemas import BleedDayUpsert

    owner, owner_headers = await _register(client, "owner@example.com", "Owner")
    _, manager_headers = await _register(client, "manager@example.com", "Manager")
    invite = await client.post(
        "/api/health/access",
        headers=owner_headers,
        json={"email": "manager@example.com", "role": "manager"},
    )
    await client.post(
        f"/api/health/access/invitations/{invite.json()['id']}/accept", headers=manager_headers
    )
    created = await client.post(
        "/api/health/occurrences",
        headers=owner_headers,
        json={"domain": "physical", "issue_name": "Headache", "start_date": "2026-07-20"},
    )
    occurrence = await db.get(HealthOccurrence, created.json()["occurrence"]["id"])
    occurrence.source_type = "journal"
    occurrence.source_journal_id = "private-journal"
    occurrence.source_suggestion_id = "private-suggestion"
    occurrence.source_excerpt = "private journal excerpt"
    attachment = await create_telegram_attachment(
        db,
        owner["user"]["id"],
        gcs_object="users/owner/private.jpg",
        mime_type="image/jpeg",
        size_bytes=1,
    )
    link = (await claim_attachments(db, owner["user"]["id"], occurrence.id, [attachment.id]))[0]
    await upsert_bleed_day(
        db, owner["user"]["id"], BleedDayUpsert(date=date(2026, 7, 20), flow="light")
    )

    shared_timeline = await client.get(
        "/api/health/timeline",
        headers=manager_headers,
        params={"profile_user_id": owner["user"]["id"]},
    )
    shared_detail = await client.get(
        f"/api/health/issues/{created.json()['issue']['id']}",
        headers=manager_headers,
        params={"profile_user_id": owner["user"]["id"]},
    )
    shared_brief = await client.post(
        "/api/health/briefs",
        headers=manager_headers,
        params={"profile_user_id": owner["user"]["id"]},
        json={
            "domain": "physical",
            "date_from": "2026-07-01",
            "date_to": "2026-07-31",
            "issue_ids": [created.json()["issue"]["id"]],
            "include_period_overlap": True,
            "include_excerpts": True,
            "excerpt_occurrence_ids": [occurrence.id],
            "image_attachment_ids": [attachment.id],
        },
    )
    attachment_patch = await client.patch(
        f"/api/health/occurrence-attachments/{link.id}",
        headers=owner_headers,
        params={"profile_user_id": owner["user"]["id"]},
        json={"caption": "private"},
    )

    assert shared_timeline.json()[0]["cycle_timing"] is None
    shared_occurrence = shared_detail.json()["occurrences"][0]
    assert shared_occurrence["attachments"] == []
    assert shared_occurrence["source_type"] is None
    assert shared_occurrence["source_journal_id"] is None
    assert shared_occurrence["source_suggestion_id"] is None
    assert shared_occurrence["source_excerpt"] is None
    assert shared_detail.json()["period_overlap"] is None
    assert shared_brief.status_code == 201, shared_brief.text
    assert shared_brief.json()["image_attachment_ids"] == []
    assert shared_brief.json()["excerpt_occurrence_ids"] == []
    assert shared_brief.json()["include_period_overlap"] is False
    assert "private journal excerpt" not in shared_brief.json()["content_text"]
    assert "Period overlap" not in shared_brief.json()["content_text"]
    assert attachment_patch.status_code == 404

    updated = await client.patch(
        f"/api/health/occurrences/{occurrence.id}",
        headers=manager_headers,
        params={"profile_user_id": owner["user"]["id"]},
        json={"note": "manager update"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["attachments"] == []
    assert updated.json()["source_type"] is None
    assert updated.json()["source_journal_id"] is None
    assert updated.json()["source_suggestion_id"] is None
    assert updated.json()["source_excerpt"] is None


async def test_period_view_shares_timing_but_not_journal_or_attachments(client, db):
    from datetime import date

    from app.domains.health.models import HealthOccurrence
    from app.domains.health.periods import start_cycle, upsert_bleed_day
    from app.domains.health.schemas import BleedDayUpsert, MenstrualCycleCreate

    owner, owner_headers = await _register(client, "period-view-owner@example.com", "Owner")
    _, viewer_headers = await _register(client, "period-viewer@example.com", "Viewer")
    invite = await client.post(
        "/api/health/access",
        headers=owner_headers,
        json={"email": "period-viewer@example.com", "role": "manager", "period_role": "viewer"},
    )
    await client.post(
        f"/api/health/access/invitations/{invite.json()['id']}/accept", headers=viewer_headers
    )
    created = await client.post(
        "/api/health/occurrences",
        headers=owner_headers,
        json={"domain": "physical", "issue_name": "Headache", "start_date": "2026-09-01"},
    )
    occurrence = await db.get(HealthOccurrence, created.json()["occurrence"]["id"])
    occurrence.source_excerpt = "private journal text"
    await start_cycle(db, owner["user"]["id"], MenstrualCycleCreate(start_date=date(2026, 9, 1)))
    await upsert_bleed_day(
        db,
        owner["user"]["id"],
        BleedDayUpsert(date=date(2026, 9, 1), flow="light"),
    )
    await db.flush()

    timeline = await client.get(
        "/api/health/timeline",
        headers=viewer_headers,
        params={
            "profile_user_id": owner["user"]["id"],
            "date_from": "2026-09-01",
            "date_to": "2026-09-30",
        },
    )
    assert timeline.status_code == 200, timeline.text
    assert {item["item_type"] for item in timeline.json()} == {"occurrence", "period"}
    occurrence_item = next(item for item in timeline.json() if item["item_type"] == "occurrence")
    assert occurrence_item["cycle_timing"] == "During your recorded period"

    detail = await client.get(
        f"/api/health/issues/{created.json()['issue']['id']}",
        headers=viewer_headers,
        params={"profile_user_id": owner["user"]["id"]},
    )
    assert detail.json()["period_overlap"]["overlap_days"] == 1
    assert detail.json()["occurrences"][0]["source_excerpt"] is None

    brief = await client.post(
        "/api/health/briefs",
        headers=viewer_headers,
        params={"profile_user_id": owner["user"]["id"]},
        json={
            "domain": "physical",
            "date_from": "2026-09-01",
            "date_to": "2026-09-30",
            "issue_ids": [created.json()["issue"]["id"]],
            "include_period_overlap": True,
            "include_excerpts": True,
        },
    )
    assert brief.status_code == 201, brief.text
    assert "Cycle timing" in brief.json()["content_text"]
    assert "private journal text" not in brief.json()["content_text"]
    assert brief.json()["include_period_overlap"] is True
    assert brief.json()["include_excerpts"] is False


async def test_contributor_cannot_auto_merge_owner_issues(client, monkeypatch):
    from app.domains.health.schemas import HealthIssueMatchDecision

    owner, owner_headers = await _register(client, "owner@example.com", "Owner")
    _, contributor_headers = await _register(client, "contributor@example.com", "Contributor")
    first = await client.post(
        "/api/health/occurrences",
        headers=owner_headers,
        json={"domain": "physical", "issue_name": "Headache", "start_date": "2026-07-20"},
    )
    invite = await client.post(
        "/api/health/access",
        headers=owner_headers,
        json={"email": "contributor@example.com", "role": "contributor"},
    )
    await client.post(
        f"/api/health/access/invitations/{invite.json()['id']}/accept", headers=contributor_headers
    )

    async def auto_merge(*_args):
        return HealthIssueMatchDecision(
            action="auto_merge", candidate_issue_id=first.json()["issue"]["id"]
        )

    monkeypatch.setattr("app.domains.health.occurrences.assess_health_similarity", auto_merge)
    response = await client.post(
        "/api/health/occurrences",
        headers=contributor_headers,
        params={"profile_user_id": owner["user"]["id"]},
        json={"domain": "physical", "issue_name": "Tension headache", "start_date": "2026-07-21"},
    )

    assert response.status_code == 201, response.text
    assert response.json()["merge"] is None
    assert response.json()["issue"]["id"] != first.json()["issue"]["id"]


async def test_owner_only_period_route_rejects_shared_profile_query(client):
    _, headers = await _register(client, "owner@example.com", "Owner")

    response = await client.get(
        "/api/health/period",
        headers=headers,
        params={"date_from": "2026-07-01", "date_to": "2026-07-31", "profile_user_id": "other"},
    )

    assert response.status_code == 404
