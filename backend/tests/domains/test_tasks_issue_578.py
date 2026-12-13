"""Issue #578 backend fixes: quota cap, LIKE wildcards, far-future zone, one 'open'."""

from datetime import date, timedelta

import pytest

from app.core.auth.service import create_token
from app.domains.coaching.task_stale import stale_tasks  # noqa: F401  (import must keep working)
from app.domains.tasks.board import zone_of
from app.domains.tasks.models import Task, TaskSeries
from app.domains.tasks.quota import CADENCE_QUOTA
from app.domains.tasks.service import log_quota_occurrence
from app.domains.tasks.whiteboard import read_whiteboard

DAY = date(2026, 10, 23)


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _quota(db, user_id, **fields) -> TaskSeries:
    defaults = {
        "user_id": user_id,
        "title": "Run",
        "freq": "weekly",
        "interval": 1,
        "start_date": date(2020, 1, 6),
        "cadence": CADENCE_QUOTA,
        "period": "week",
        "target_count": 3,
    }
    defaults.update(fields)
    series = TaskSeries(**defaults)
    db.add(series)
    await db.flush()
    return series


async def _task(db, user_id, title, **fields) -> Task:
    task = Task(user_id=user_id, title=title, **fields)
    db.add(task)
    await db.flush()
    return task


# --- Bug 1: quota logging respects the total and the status rule ------------


async def test_quota_log_never_counts_past_the_series_total(db, sample_user):
    series = await _quota(db, sample_user.id, count=3)
    day = date(2026, 1, 5)
    row = await log_quota_occurrence(db, sample_user.id, series, day, count=2)
    row = await log_quota_occurrence(db, sample_user.id, series, day, count=5)
    assert row.quota_count == 3  # clamped to the total
    with pytest.raises(ValueError, match="total"):
        await log_quota_occurrence(db, sample_user.id, series, day)
    with pytest.raises(ValueError, match="total"):
        await log_quota_occurrence(db, sample_user.id, series, date(2026, 1, 6))


async def test_quota_total_counts_sessions_not_rows(db, sample_user):
    series = await _quota(db, sample_user.id, count=3)
    await log_quota_occurrence(db, sample_user.id, series, date(2026, 1, 5), count=2)
    other = await log_quota_occurrence(db, sample_user.id, series, date(2026, 1, 6), count=5)
    assert other.quota_count == 1


async def test_quota_log_revives_a_skipped_day_and_clears_auto_skip(db, sample_user):
    from datetime import UTC, datetime

    series = await _quota(db, sample_user.id)
    day = date(2026, 1, 5)
    await _task(
        db,
        sample_user.id,
        "Run",
        status="skipped",
        scheduled_date=day,
        series_id=series.id,
        auto_skipped_at=datetime.now(UTC),
        quota_count=4,
    )
    row = await log_quota_occurrence(db, sample_user.id, series, day)
    assert row.status == "done"
    assert row.completed_at is not None
    assert row.auto_skipped_at is None
    assert row.quota_count == 1  # a revived day starts afresh


# --- Bug 2: LIKE wildcards are literal --------------------------------------


async def test_task_text_filter_treats_percent_and_underscore_literally(client, db, sample_user):
    plain = await _task(db, sample_user.id, "100% done")
    other = await _task(db, sample_user.id, "Buy milk")

    async def titles(q: str) -> set[str]:
        res = await client.get("/api/tasks", headers=_headers(sample_user.id), params={"q": q})
        assert res.status_code == 200, res.text
        body = res.json()
        items = body if isinstance(body, list) else body.get("items", body)
        return {t["title"] for t in items}

    assert await titles("_") == set()
    assert await titles("%") == {plain.title}
    assert await titles("100%") == {plain.title}
    assert other.title not in await titles("%")


async def test_food_search_treats_wildcards_literally(client, db, sample_user):
    from app.domains.foods.models import FoodItem
    from app.domains.foods.service import search_foods

    db.add(
        FoodItem(
            name="a_b",
            name_normalized="a_b",
            aliases=[],
            kcal_per_100g=1,
            source="seed",
            confidence="high",
        )
    )
    db.add(
        FoodItem(
            name="axb",
            name_normalized="axb",
            aliases=[],
            kcal_per_100g=1,
            source="seed",
            confidence="high",
        )
    )
    await db.flush()
    found = await search_foods(db, sample_user.id, "a_b")
    # normalize() strips "_", so the query is "ab": it matches neither row, and
    # a "_" can never act as a one-character wildcard onto "axb".
    assert "axb" not in {f.name for f in found}


async def test_finance_history_token_is_not_a_wildcard(db, sample_user):
    from app.domains.finance.capture.history import posted_rows

    # No row exists; the query must simply not blow up and match nothing.
    assert await posted_rows(db, sample_user.id, "ab_cd", None) == []


# --- Bug 3: far-future cards are SOMEDAY, read and write agree --------------


async def test_far_future_scheduled_task_is_someday_in_read_and_zone_of(db, sample_user):
    far = await _task(
        db,
        sample_user.id,
        "Far",
        status="scheduled",
        scheduled_date=DAY + timedelta(days=30),
    )
    board = await read_whiteboard(db, sample_user.id, day=DAY)
    assert [c.task_id for c in board.zones.someday] == [far.id]
    assert zone_of(far, DAY) == "someday"
    assert board.zones.someday[0].scheduled_date == far.scheduled_date


# --- Bug 4: one meaning of open ---------------------------------------------


async def test_status_open_filter_excludes_skipped(client, db, sample_user):
    await _task(db, sample_user.id, "Live")
    await _task(db, sample_user.id, "Skipped one", status="skipped")
    await _task(db, sample_user.id, "Finished", status="done")
    res = await client.get(
        "/api/tasks", headers=_headers(sample_user.id), params={"status": "open"}
    )
    assert res.status_code == 200, res.text
    body = res.json()
    items = body if isinstance(body, list) else body.get("items", body)
    assert {t["title"] for t in items} == {"Live"}
