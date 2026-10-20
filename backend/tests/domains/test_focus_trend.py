from datetime import UTC, date, datetime, timedelta

from app.domains.mental.service import compute_follow_through, compute_trend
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
    assert len(trend.days) == 5
    assert by_date[start.isoformat()].focus_quality == 5.0
    assert by_date[end.isoformat()].focus_quality == 1.0
    assert by_date[end.isoformat()].below_baseline is True
    assert by_date[start.isoformat()].below_baseline is False
