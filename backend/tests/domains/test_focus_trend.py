from datetime import UTC, date, datetime, timedelta

from app.domains.mental.service import (
    compute_follow_through,
    compute_trend,
    get_focus_dashboard,
)
from app.domains.planner.models import SessionFeedback, TimeBlock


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


async def test_follow_through_counts_done_dropped_and_rate(db, sample_user):
    day = date(2026, 6, 20)
    for _ in range(3):
        db.add(TimeBlock(**_block_kwargs(day, 9, user_id=sample_user.id, status="done")))
    db.add(TimeBlock(**_block_kwargs(day, 10, user_id=sample_user.id, status="cancelled")))
    await db.flush()
    follow_through = await compute_follow_through(db, sample_user.id, day, day)
    assert follow_through.done == 3
    assert follow_through.dropped == 1
    assert follow_through.rate == 0.75


async def test_follow_through_zero_total_is_zero_rate(db, sample_user):
    day = date(2026, 6, 20)
    follow_through = await compute_follow_through(db, sample_user.id, day, day)
    assert follow_through.done == 0
    assert follow_through.dropped == 0
    assert follow_through.rate == 0.0


async def test_trend_flags_below_baseline_per_day(db, sample_user):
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
    assert len(trend.days) == 5
    assert by_date[start.isoformat()].focus_quality == 5.0
    assert by_date[end.isoformat()].focus_quality == 1.0
    assert by_date[end.isoformat()].below_baseline is True
    assert by_date[start.isoformat()].below_baseline is False


async def test_follow_through_uses_local_day_bounds_for_ist(db, sample_user):
    """UTC+05:30 regression (#168): 19:00-23:00 UTC on 6/19 is 00:30-04:30 IST on 6/20."""
    sample_user.timezone = "Asia/Kolkata"
    await db.flush()
    day = date(2026, 6, 20)
    for hours in range(5):
        start = datetime(2026, 6, 19, 19 + hours, 0, tzinfo=UTC)
        db.add(
            TimeBlock(
                user_id=sample_user.id,
                title="early",
                block_type="focus",
                source="manual",
                starts_at=start,
                ends_at=start + timedelta(hours=1),
                status="done",
            )
        )
    await db.flush()

    follow_through = await compute_follow_through(db, sample_user.id, day, day)
    assert follow_through.done == 5
    assert follow_through.rate == 1.0


async def test_day_ratings_bucket_by_local_date_for_ist(db, sample_user):
    """UTC+05:30 regression (#168): a 00:30 IST block belongs to that local day."""
    sample_user.timezone = "Asia/Kolkata"
    await db.flush()
    day = date(2026, 6, 20)
    block = TimeBlock(
        user_id=sample_user.id,
        title="boundary",
        block_type="focus",
        source="manual",
        starts_at=datetime(2026, 6, 19, 19, 0, tzinfo=UTC),  # 00:30 IST on 6/20
        ends_at=datetime(2026, 6, 19, 20, 0, tzinfo=UTC),
        status="done",
    )
    db.add(block)
    await db.flush()
    await _seed_feedback(db, sample_user.id, block, 5)

    trend = await compute_trend(db, sample_user.id, day, day)
    assert trend.days[0].focus_quality == 5.0


async def test_focus_dashboard_formats_block_times_in_local_time(db, sample_user):
    """UTC+05:30 regression (#168): 03:30 UTC renders as 09:00 IST, not 03:30."""
    sample_user.timezone = "Asia/Kolkata"
    await db.flush()
    day = date(2026, 6, 20)
    db.add(
        TimeBlock(
            user_id=sample_user.id,
            title="Deep work",
            block_type="focus",
            source="manual",
            starts_at=datetime(2026, 6, 20, 3, 30, tzinfo=UTC),
            ends_at=datetime(2026, 6, 20, 4, 30, tzinfo=UTC),
            status="planned",
        )
    )
    await db.flush()

    dashboard = await get_focus_dashboard(db, sample_user.id, day)
    assert dashboard["blocks"][0]["start_time"] == "09:00"
    assert dashboard["blocks"][0]["end_time"] == "10:00"


async def test_trend_reads_a_month_in_as_many_queries_as_a_day(db, sample_user):
    """One batched read per source, never one query set per day (#557)."""
    from sqlalchemy import event

    sample_user.timezone = "UTC"
    for offset in range(28):
        db.add(
            TimeBlock(
                **_block_kwargs(
                    date(2026, 6, 1) + timedelta(days=offset), 9, user_id=sample_user.id
                )
            )
        )
    await db.flush()
    statements: list[str] = []

    def count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    engine = db.bind.sync_engine
    event.listen(engine, "before_cursor_execute", count)
    try:
        await compute_trend(db, sample_user.id, date(2026, 6, 1), date(2026, 6, 1))
        one_day = len(statements)
        statements.clear()
        month = await compute_trend(db, sample_user.id, date(2026, 6, 1), date(2026, 6, 28))
        many_days = len(statements)
    finally:
        event.remove(engine, "before_cursor_execute", count)

    assert many_days == one_day
    assert len(month.days) == 28
    assert month.plan_vs_reality.planned_min == 28 * 60


async def test_trend_counts_distraction_in_focus_only(db, sample_user):
    """Tracked use outside every focus block is not an open or a slipped minute."""
    from app.domains.wellbeing.models import WellbeingDevice, WellbeingEvent

    sample_user.timezone = "UTC"
    day = date(2026, 6, 20)
    db.add(TimeBlock(**_block_kwargs(day, 9, user_id=sample_user.id)))
    device = WellbeingDevice(user_id=sample_user.id, name="Chrome", token_hash="x")
    db.add(device)
    await db.flush()
    for kind, hour, minute in (
        ("tab_focused", 9, 10),
        ("tab_blurred", 9, 20),
        ("tab_focused", 21, 0),
        ("tab_blurred", 21, 30),
    ):
        db.add(
            WellbeingEvent(
                user_id=sample_user.id,
                device_id=device.id,
                event_type=kind,
                domain="reddit.com",
                platform="web",
                occurred_at=datetime(2026, 6, 20, hour, minute, tzinfo=UTC),
            )
        )
    await db.flush()

    trend = await compute_trend(db, sample_user.id, day, day, now=datetime(2026, 6, 21, tzinfo=UTC))

    only = trend.days[0]
    assert (only.opens, only.in_block_distraction_minutes, only.focused_min) == (1, 10, 50)
