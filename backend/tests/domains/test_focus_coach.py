from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, patch

from sqlalchemy import inspect

from app.domains.mental.coach_service import (
    build_today_drillin,
    compute_follow_through,
    compute_trend,
)
from app.domains.mental.coach_signals import (
    detect_follow_through_drop,
    detect_reliable_category,
    detect_time_of_day_quality,
    detect_top_rupture_source,
)
from app.domains.planner.models import SessionFeedback, TimeBlock


def test_piece2_session_feedback_model_present():
    """Piece 2 hard dependency: SessionFeedback with focus/work ratings must exist."""
    from app.domains.planner.models import SessionFeedback  # noqa: F401

    columns = {c.name for c in inspect(SessionFeedback).columns}
    assert "focus_rating" in columns, (
        "Piece 2 not detected: SessionFeedback.focus_rating missing. "
        "Build Piece 2 before this plan."
    )
    assert "work_rating" in columns
    assert "time_block_id" in columns


def test_piece2_timeblock_status_supports_done_missed():
    """TimeBlock.status must accept done/missed."""
    block = TimeBlock(
        user_id="x",
        title="t",
        block_type="focus",
        source="manual",
        starts_at="2026-07-03T09:00:00",
        ends_at="2026-07-03T10:00:00",
        status="done",
    )
    assert block.status == "done"


def _block_kwargs(day: date, hour: int, **overrides) -> dict:
    start = datetime.combine(day, datetime.min.time(), tzinfo=UTC).replace(hour=hour)
    base = dict(
        user_id="u",
        title="focus",
        block_type="focus",
        source="manual",
        starts_at=start,
        ends_at=start + timedelta(hours=1),
        status="done",
    )
    base.update(overrides)
    return base


async def _seed_feedback(db, user_id, block, focus_rating, work_rating=4):
    db.add(
        SessionFeedback(
            user_id=user_id,
            time_block_id=block.id,
            focus_rating=focus_rating,
            work_rating=work_rating,
            note="",
        )
    )
    await db.flush()


async def test_time_of_day_quality_fires_when_morning_beats_afternoon(db, sample_user):
    day = date(2026, 6, 20)
    for i in range(4):
        morning = TimeBlock(**_block_kwargs(day, 9 + i, user_id=sample_user.id, status="done"))
        afternoon = TimeBlock(**_block_kwargs(day, 14 + i, user_id=sample_user.id, status="done"))
        db.add_all([morning, afternoon])
        await db.flush()
        await _seed_feedback(db, sample_user.id, morning, 5)
        await _seed_feedback(db, sample_user.id, afternoon, 2)
    sig = await detect_time_of_day_quality(db, sample_user.id, day - timedelta(days=6), day)
    assert sig is not None
    assert sig.kind == "time_of_day_quality"
    assert "focus_rating by time-of-day" in sig.evidence


async def test_time_of_day_quality_returns_none_with_too_few_sessions(db, sample_user):
    day = date(2026, 6, 20)
    morning = TimeBlock(**_block_kwargs(day, 9, user_id=sample_user.id))
    db.add(morning)
    await db.flush()
    await _seed_feedback(db, sample_user.id, morning, 5)
    assert await detect_time_of_day_quality(db, sample_user.id, day, day) is None


async def test_reliable_category_fires_for_high_done_rate(db, sample_user):
    day = date(2026, 6, 20)
    for _ in range(5):
        db.add(
            TimeBlock(
                **_block_kwargs(
                    day,
                    9,
                    user_id=sample_user.id,
                    status="done",
                    effort_category="exercise",
                )
            )
        )
    await db.flush()
    sig = await detect_reliable_category(db, sample_user.id, day, day)
    assert sig is not None
    assert sig.kind == "reliable_category"
    assert sig.comparison["category"] == "exercise"


async def test_reliable_category_returns_none_under_min_sessions(db, sample_user):
    day = date(2026, 6, 20)
    for _ in range(2):
        db.add(
            TimeBlock(
                **_block_kwargs(
                    day,
                    9,
                    user_id=sample_user.id,
                    status="done",
                    effort_category="exercise",
                )
            )
        )
    await db.flush()
    assert await detect_reliable_category(db, sample_user.id, day, day) is None


async def test_follow_through_drop_fires_when_rate_drops_15pts(db, sample_user):
    this_week = date(2026, 6, 27)
    last_week = date(2026, 6, 20)
    for _ in range(8):
        db.add(TimeBlock(**_block_kwargs(last_week, 9, user_id=sample_user.id, status="done")))
    for _ in range(2):
        db.add(TimeBlock(**_block_kwargs(last_week, 10, user_id=sample_user.id, status="missed")))
    for _ in range(4):
        db.add(TimeBlock(**_block_kwargs(this_week, 9, user_id=sample_user.id, status="done")))
    for _ in range(6):
        db.add(TimeBlock(**_block_kwargs(this_week, 10, user_id=sample_user.id, status="missed")))
    await db.flush()
    sig = await detect_follow_through_drop(
        db, sample_user.id, this_week - timedelta(days=6), this_week
    )
    assert sig is not None
    assert sig.kind == "follow_through_drop"


async def test_follow_through_drop_returns_none_when_stable(db, sample_user):
    day = date(2026, 6, 27)
    for _ in range(5):
        db.add(TimeBlock(**_block_kwargs(day, 9, user_id=sample_user.id, status="done")))
    await db.flush()
    assert (
        await detect_follow_through_drop(db, sample_user.id, day - timedelta(days=6), day) is None
    )


async def test_top_rupture_source_returns_none_below_threshold(db, sample_user):
    day = date(2026, 6, 20)
    assert await detect_top_rupture_source(db, sample_user.id, day, day) is None


async def test_top_rupture_source_skips_in_progress_blocks(db, sample_user):
    """In-progress focus sessions have ends_at=NULL and must not break compliance math."""
    day = date(2026, 6, 20)
    db.add(
        TimeBlock(
            **_block_kwargs(day, 9, user_id=sample_user.id, status="in_progress", ends_at=None)
        )
    )
    await db.flush()
    assert await detect_top_rupture_source(db, sample_user.id, day, day) is None


async def test_follow_through_counts_done_missed_and_rate(db, sample_user):
    day = date(2026, 6, 20)
    for _ in range(3):
        db.add(TimeBlock(**_block_kwargs(day, 9, user_id=sample_user.id, status="done")))
    db.add(TimeBlock(**_block_kwargs(day, 10, user_id=sample_user.id, status="missed")))
    await db.flush()
    follow_through = await compute_follow_through(db, sample_user.id, day, day)
    assert follow_through.done == 3
    assert follow_through.missed == 1
    assert follow_through.rate == 0.75


async def test_follow_through_zero_total_is_zero_rate(db, sample_user):
    day = date(2026, 6, 20)
    follow_through = await compute_follow_through(db, sample_user.id, day, day)
    assert follow_through.done == 0
    assert follow_through.missed == 0
    assert follow_through.rate == 0.0


async def test_trend_loops_per_day_and_flags_below_baseline(db, sample_user):
    start = date(2026, 6, 16)
    end = date(2026, 6, 20)
    first = TimeBlock(**_block_kwargs(start, 9, user_id=sample_user.id, status="done"))
    last = TimeBlock(**_block_kwargs(end, 9, user_id=sample_user.id, status="done"))
    db.add_all([first, last])
    await db.flush()
    await _seed_feedback(db, sample_user.id, first, 5)
    await _seed_feedback(db, sample_user.id, last, 1)
    trend = await compute_trend(db, sample_user.id, start, end)
    by_date = {day_item.day: day_item for day_item in trend.days}
    assert by_date[start.isoformat()].focus_quality == 5.0
    assert by_date[end.isoformat()].focus_quality == 1.0
    assert by_date[end.isoformat()].below_baseline is True
    assert by_date[start.isoformat()].below_baseline is False


async def test_today_drillin_reuses_focus_dashboard_and_adds_status_feedback(db, sample_user):
    day = date(2026, 6, 20)
    block = TimeBlock(
        **_block_kwargs(day, 9, user_id=sample_user.id, status="done", title="Deep work")
    )
    db.add(block)
    await db.flush()
    await _seed_feedback(db, sample_user.id, block, 4, work_rating=3)
    today = await build_today_drillin(db, sample_user.id, day)
    assert len(today.sessions) == 1
    session = today.sessions[0]
    assert session.block_id == block.id
    assert session.status == "done"
    assert session.feedback is not None
    assert session.feedback["focus_rating"] == 4


async def test_focus_coach_endpoint_returns_three_layers_empty_when_no_data(client):
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "empty@e.com",
            "password": "secret123",  # noqa: S105  # pragma: allowlist secret
            "name": "Empty",
        },
    )
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    result = await client.get("/api/mental/focus-coach", headers=headers)
    assert result.status_code == 200, result.text
    body = result.json()
    assert set(body) >= {"suggestions", "trend", "today"}
    assert body["suggestions"] == []
    assert "days" in body["trend"]
    assert "sessions" in body["today"]


async def test_focus_coach_endpoint_respects_weeks_param(client):
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "weeks@e.com",
            "password": "secret123",  # noqa: S105  # pragma: allowlist secret
            "name": "Weeks",
        },
    )
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    result = await client.get("/api/mental/focus-coach?weeks=3", headers=headers)
    assert result.status_code == 200, result.text
    assert len(result.json()["trend"]["days"]) == 21


async def test_focus_coach_fallback_when_llm_fails(client, db, sample_user):
    from app.core.time import today as user_today

    day = await user_today(db, sample_user.id)
    for _ in range(5):
        db.add(
            TimeBlock(
                **_block_kwargs(
                    day,
                    9,
                    user_id=sample_user.id,
                    status="done",
                    effort_category="exercise",
                )
            )
        )
    await db.flush()

    from app.core.auth.service import hash_password

    sample_user.email = "fallback@e.com"
    sample_user.password_hash = hash_password("secret123")
    await db.flush()
    login = await client.post(
        "/api/auth/login",
        json={
            "email": "fallback@e.com",
            "password": "secret123",  # noqa: S105  # pragma: allowlist secret
        },
    )
    headers = {"Authorization": f"Bearer {login.json()['token']}"}

    with patch("app.domains.mental.coach_service.FocusCoachComposer") as mock_composer:
        mock_composer.return_value.compose = AsyncMock(side_effect=RuntimeError("llm down"))
        result = await client.get("/api/mental/focus-coach", headers=headers)

    assert result.status_code == 200, result.text
    body = result.json()
    assert body["suggestions"]
    assert all(item["evidence"] for item in body["suggestions"])


async def test_old_focus_dashboard_endpoint_still_works(client):
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "old@e.com",
            "password": "secret123",  # noqa: S105  # pragma: allowlist secret
            "name": "Old",
        },
    )
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    result = await client.get("/api/mental/focus-dashboard?date=2026-07-03", headers=headers)
    assert result.status_code == 200, result.text
