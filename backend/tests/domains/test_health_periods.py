from datetime import date

import pytest
from fastapi import HTTPException

from app.domains.health.period_router import (
    delete_bleed_day_route,
    list_bleed_days_route,
    upsert_bleed_day_route,
)
from app.domains.health.periods import (
    cycle_context,
    delete_bleed_day,
    list_bleed_days,
    period_overlap,
    start_cycle,
    update_cycle,
    upsert_bleed_day,
)
from app.domains.health.schemas import BleedDayUpsert, MenstrualCycleCreate, MenstrualCycleUpdate
from app.domains.profiles.models import UserProfile


@pytest.fixture
async def female_user(db, sample_user):
    db.add(UserProfile(user_id=sample_user.id, sex_at_birth="female"))
    await db.flush()
    return sample_user


async def test_upsert_changes_and_lists_past_bleed_day(db, female_user):
    day = date(2025, 7, 21)

    created = await upsert_bleed_day(
        db, female_user.id, BleedDayUpsert(date=day, flow="light", note="first")
    )
    changed = await upsert_bleed_day(
        db, female_user.id, BleedDayUpsert(date=day, flow="heavy", note="changed")
    )

    assert created.id == changed.id
    assert [
        (row.date, row.flow, row.note)
        for row in await list_bleed_days(db, female_user.id, day, day)
    ] == [(day, "heavy", "changed")]


async def test_delete_bleed_day_removes_only_that_users_day(db, female_user):
    from app.core.models import User

    day = date(2026, 7, 21)
    other_user = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other_user)
    await db.flush()
    await upsert_bleed_day(db, female_user.id, BleedDayUpsert(date=day, flow="medium"))
    await upsert_bleed_day(db, other_user.id, BleedDayUpsert(date=day, flow="light"))

    await delete_bleed_day(db, female_user.id, day)

    assert await list_bleed_days(db, female_user.id, day, day) == []
    assert len(await list_bleed_days(db, other_user.id, day, day)) == 1


async def test_period_correction_recalculates_overlap(db, female_user):
    dates = {date(2026, 7, 20), date(2026, 7, 21), date(2026, 7, 22)}
    await upsert_bleed_day(
        db,
        female_user.id,
        BleedDayUpsert(date=date(2026, 7, 21), flow="medium"),
    )
    assert (await period_overlap(db, female_user.id, dates)).overlap_days == 1
    await delete_bleed_day(db, female_user.id, date(2026, 7, 21))
    assert (await period_overlap(db, female_user.id, dates)).overlap_days == 0


async def test_period_overlap_returns_zero_without_dates(db, female_user):
    assert (await period_overlap(db, female_user.id, set())).model_dump() == {
        "reported_days": 0,
        "overlap_days": 0,
        "overlap_dates": [],
    }


async def test_cycle_context_builds_then_estimates_from_recorded_starts(db, female_user):
    await start_cycle(db, female_user.id, MenstrualCycleCreate(start_date=date(2026, 6, 1)))
    await update_cycle(
        db,
        female_user.id,
        date(2026, 6, 1),
        MenstrualCycleUpdate(end_date=date(2026, 6, 5)),
    )
    building = await cycle_context(db, female_user.id, date(2026, 6, 7))
    assert building.model_dump() == {
        "label": "2 days after your recorded period ended",
        "confidence": "building",
        "estimated_next_start": None,
    }

    await start_cycle(db, female_user.id, MenstrualCycleCreate(start_date=date(2026, 6, 29)))
    await update_cycle(
        db,
        female_user.id,
        date(2026, 6, 29),
        MenstrualCycleUpdate(end_date=date(2026, 7, 3)),
    )
    estimated = await cycle_context(db, female_user.id, date(2026, 7, 22))
    assert estimated.label == "5 days before your estimated next period"
    assert estimated.estimated_next_start == date(2026, 7, 27)


async def test_period_routes_require_female_profile(db, sample_user):
    with pytest.raises(HTTPException, match="Female") as exc:
        await list_bleed_days_route(date(2026, 7, 1), date(2026, 7, 31), sample_user, db)
    assert exc.value.status_code == 403

    db.add(UserProfile(user_id=sample_user.id, sex_at_birth="male"))
    await db.flush()
    with pytest.raises(HTTPException) as exc:
        await upsert_bleed_day_route(
            date(2026, 7, 21), BleedDayUpsert(date=date(2026, 7, 21), flow="light"), sample_user, db
        )
    assert exc.value.status_code == 403

    with pytest.raises(ValueError, match="Invalid bleed flow"):
        BleedDayUpsert(date=date(2026, 7, 21), flow="invalid")


async def test_period_routes_accept_valid_flow_and_reject_mismatched_date(db, female_user):
    saved = await upsert_bleed_day_route(
        date(2026, 7, 21),
        BleedDayUpsert(date=date(2026, 7, 21), flow="spotting", note="note"),
        female_user,
        db,
    )
    assert saved.flow == "spotting"

    with pytest.raises(HTTPException) as exc:
        await upsert_bleed_day_route(
            date(2026, 7, 21),
            BleedDayUpsert(date=date(2026, 7, 22), flow="light"),
            female_user,
            db,
        )
    assert exc.value.status_code == 422

    assert (await delete_bleed_day_route(date(2026, 7, 21), female_user, db))["ok"] is True


async def test_period_contributor_writes_owner_period_and_manager_corrects(client, db):
    async def register(email: str, name: str):
        response = await client.post(
            "/api/auth/register", json={"email": email, "password": "p", "name": name}
        )
        return response.json()

    owner = await register("period-owner@example.com", "Owner")
    contributor = await register("period-contributor@example.com", "Contributor")
    manager = await register("period-manager@example.com", "Manager")
    db.add(UserProfile(user_id=owner["user"]["id"], sex_at_birth="female"))
    await db.flush()

    owner_headers = {"Authorization": f"Bearer {owner['token']}"}
    contributor_headers = {"Authorization": f"Bearer {contributor['token']}"}
    manager_headers = {"Authorization": f"Bearer {manager['token']}"}
    for email, headers, period_role in [
        ("period-contributor@example.com", contributor_headers, "contributor"),
        ("period-manager@example.com", manager_headers, "manager"),
    ]:
        invite = await client.post(
            "/api/health/access",
            headers=owner_headers,
            json={"email": email, "role": "manager", "period_role": period_role},
        )
        assert invite.status_code == 201, invite.text
        accepted = await client.post(
            f"/api/health/access/invitations/{invite.json()['id']}/accept", headers=headers
        )
        assert accepted.status_code == 200, accepted.text

    started = await client.post(
        "/api/health/period/cycles",
        params={"profile_user_id": owner["user"]["id"]},
        headers=contributor_headers,
        json={"start_date": "2026-09-01"},
    )
    assert started.status_code == 200, started.text
    bleed = await client.put(
        "/api/health/period/2026-09-01",
        params={"profile_user_id": owner["user"]["id"]},
        headers=contributor_headers,
        json={"date": "2026-09-01", "flow": "light"},
    )
    assert bleed.status_code == 200, bleed.text
    listed = await client.get(
        "/api/health/period",
        params={
            "profile_user_id": owner["user"]["id"],
            "date_from": "2026-09-01",
            "date_to": "2026-09-30",
        },
        headers=contributor_headers,
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()[0]["recorded_by"]["name"] == "Contributor"
    context = await client.get(
        "/api/health/period/context",
        params={
            "profile_user_id": owner["user"]["id"],
            "date_from": "2026-09-01",
            "date_to": "2026-09-30",
        },
        headers=contributor_headers,
    )
    assert context.status_code == 200, context.text
    assert context.json()["cycles"][0]["recorded_by"]["name"] == "Contributor"
    ended = await client.put(
        "/api/health/period/cycles/2026-09-01",
        params={"profile_user_id": owner["user"]["id"]},
        headers=contributor_headers,
        json={"end_date": "2026-09-02"},
    )
    assert ended.status_code == 200, ended.text
    corrected = await client.put(
        "/api/health/period/cycles/2026-09-01",
        params={"profile_user_id": owner["user"]["id"]},
        headers=manager_headers,
        json={"end_date": "2026-09-01"},
    )
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["recorded_by"]["name"] == "Contributor"
    assert (
        await client.delete(
            "/api/health/period/cycles/2026-09-01",
            params={"profile_user_id": owner["user"]["id"]},
            headers=contributor_headers,
        )
    ).status_code == 404
    assert (
        await client.delete(
            "/api/health/period/cycles/2026-09-01",
            params={"profile_user_id": owner["user"]["id"]},
            headers=manager_headers,
        )
    ).status_code == 200
