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
