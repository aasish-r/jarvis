"""The weekly review and the behaviour contract (#188).

The review is four steps and stops. These tests pin the things a rewrite of the
weekly surface could quietly break: the numbers are counts (never a score), the
pattern carries a real sample size, steps cannot be skipped, and step four
creates exactly one series and one contract — including on a retry.
"""

from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlalchemy import select

from app.core.time import day_bounds, to_local, user_tz
from app.core.time import today as user_today
from app.domains.coaching.disposition_models import CoachingDisposition
from app.domains.coaching.review import (
    _default_review_week,
    answer_step,
    current_review,
    read_review,
)
from app.domains.coaching.review_models import CoachBehaviourContract, CoachWeeklyReview
from app.domains.planner.models import SlotSeries, TimeBlock

BEHAVIOUR = {
    "text": "Run twice this week",
    "anchor": "After I pour my morning coffee",
    "bad_day_minimum": "Ten minutes counts",
    "if_then": "If it rains, I use the treadmill",
}


async def _local_start(db, user_id: str, day: date) -> datetime:
    """09:00 on the user's local day, stored as the naive UTC instant."""
    start_utc, _ = await day_bounds(db, user_id, day)
    return (start_utc + timedelta(hours=9)).replace(tzinfo=None)


async def _block(db, user_id: str, day: date, *, title: str, status: str = "planned") -> TimeBlock:
    starts_at = await _local_start(db, user_id, day)
    block = TimeBlock(
        user_id=user_id,
        title=title,
        block_type="focus",
        life_area="work",
        source="manual",
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=45),
        status=status,
    )
    db.add(block)
    await db.flush()
    return block


async def _disposition(
    db, user_id: str, block: TimeBlock, *, status: str, reason: str | None
) -> CoachingDisposition:
    tz = await user_tz(db, user_id)
    row = CoachingDisposition(
        user_id=user_id,
        ref_type="time_block",
        ref_id=block.id,
        status=status,
        reason=reason,
        resolved_at=datetime.now(UTC).replace(tzinfo=None),
        resolution_day=to_local(block.starts_at, tz).date(),
    )
    db.add(row)
    await db.flush()
    return row


async def _seed_week(db, user_id: str, week_start: date) -> None:
    """One done, one moved, one dropped, one still open — four planned items."""
    done = await _block(db, user_id, week_start, title="Deep work", status="done")
    moved = await _block(db, user_id, week_start + timedelta(days=1), title="Long run")
    dropped = await _block(db, user_id, week_start + timedelta(days=2), title="Gym")
    await _block(db, user_id, week_start + timedelta(days=3), title="Reading")
    await _disposition(db, user_id, moved, status="moved", reason="capacity")
    await _disposition(db, user_id, dropped, status="dropped", reason="capacity")
    assert done.id


async def _walk_to_step_four(db, user_id: str, week_start: date):
    await answer_step(db, user_id, week_start, 1, {})
    await answer_step(db, user_id, week_start, 2, {})
    await answer_step(db, user_id, week_start, 3, {"change": "Run before work"})
    return await answer_step(db, user_id, week_start, 4, BEHAVIOUR)


@pytest.mark.asyncio
async def test_fresh_draft_starts_at_one_with_real_counts_not_a_score(db, sample_user):
    today = await user_today(db, sample_user.id)
    week_start = _default_review_week(today)
    await _seed_week(db, sample_user.id, week_start)

    draft = await current_review(db, sample_user.id)

    assert draft.week_start == week_start
    assert draft.week_end == week_start + timedelta(days=6)
    assert draft.step == 1
    assert draft.numbers is not None
    assert (
        draft.numbers.planned,
        draft.numbers.done,
        draft.numbers.moved,
        draft.numbers.dropped,
        draft.numbers.open,
    ) == (4, 1, 1, 1, 1)
    assert draft.change is None
    assert draft.behaviour is None
    # Honest wording: counts and a sample size, never a grade.
    assert "score" not in draft.pattern.statement.lower()
    assert "rate" not in draft.pattern.statement.lower()
    assert draft.pattern.sample_size == 2
    assert "2 of the 2" in draft.pattern.statement


@pytest.mark.asyncio
async def test_reading_the_draft_twice_does_not_create_a_second_row(db, sample_user):
    first = await current_review(db, sample_user.id)
    second = await current_review(db, sample_user.id)

    rows = (await db.execute(select(CoachWeeklyReview))).scalars().all()

    assert first.id == second.id
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_out_of_order_and_unknown_steps_are_rejected(db, sample_user):
    today = await user_today(db, sample_user.id)
    week_start = _default_review_week(today)
    await current_review(db, sample_user.id, week_start=week_start)

    with pytest.raises(ValueError):
        await answer_step(db, sample_user.id, week_start, 2, {})
    with pytest.raises(ValueError):
        await answer_step(db, sample_user.id, week_start, 9, {})

    await answer_step(db, sample_user.id, week_start, 1, {})
    with pytest.raises(ValueError):
        await answer_step(db, sample_user.id, week_start, 3, {"change": "Too early"})


@pytest.mark.asyncio
async def test_step_three_requires_a_change_and_step_four_all_fields(db, sample_user):
    today = await user_today(db, sample_user.id)
    week_start = _default_review_week(today)
    await answer_step(db, sample_user.id, week_start, 1, {})
    await answer_step(db, sample_user.id, week_start, 2, {})

    with pytest.raises(ValueError):
        await answer_step(db, sample_user.id, week_start, 3, {"change": "   "})

    await answer_step(db, sample_user.id, week_start, 3, {"change": "Run before work"})
    with pytest.raises(ValueError):
        await answer_step(
            db,
            sample_user.id,
            week_start,
            4,
            {**BEHAVIOUR, "anchor": " "},
        )


@pytest.mark.asyncio
async def test_step_four_creates_one_series_and_one_contract(db, sample_user):
    today = await user_today(db, sample_user.id)
    week_start = _default_review_week(today)
    await _seed_week(db, sample_user.id, week_start)

    draft = await _walk_to_step_four(db, sample_user.id, week_start)

    assert draft.step == 5
    assert draft.change == "Run before work"
    assert draft.behaviour is not None
    assert draft.behaviour.anchor == BEHAVIOUR["anchor"]
    assert draft.behaviour.bad_day_minimum == "Ten minutes counts"
    assert draft.behaviour.if_then == BEHAVIOUR["if_then"]
    assert draft.behaviour.series_id is not None

    series = (await db.execute(select(SlotSeries))).scalars().all()
    contracts = (await db.execute(select(CoachBehaviourContract))).scalars().all()

    assert len(series) == 1
    assert len(contracts) == 1

    assert series[0].id == draft.behaviour.series_id
    assert series[0].start_date == week_start + timedelta(days=7)
    assert series[0].end_date == week_start + timedelta(days=13)
    assert series[0].title == "Run twice this week"
    assert BEHAVIOUR["anchor"] in (series[0].notes or "")

    contract = contracts[0]
    assert contract.week_start == week_start
    assert contract.behaviour == "Run twice this week"
    assert contract.anchor == BEHAVIOUR["anchor"]
    assert contract.bad_day_minimum == "Ten minutes counts"
    assert contract.if_then == BEHAVIOUR["if_then"]
    assert contract.series_id == series[0].id


@pytest.mark.asyncio
async def test_reanswering_step_four_replaces_rather_than_duplicates(db, sample_user):
    today = await user_today(db, sample_user.id)
    week_start = _default_review_week(today)
    await _walk_to_step_four(db, sample_user.id, week_start)

    updated = {
        **BEHAVIOUR,
        "text": "Walk ten minutes after lunch",
        "bad_day_minimum": "Five minutes counts",
    }
    draft = await answer_step(db, sample_user.id, week_start, 4, updated)

    series = (await db.execute(select(SlotSeries))).scalars().all()
    contracts = (await db.execute(select(CoachBehaviourContract))).scalars().all()

    assert draft.step == 5
    assert len(series) == 1
    assert len(contracts) == 1
    assert series[0].title == "Walk ten minutes after lunch"
    assert contracts[0].bad_day_minimum == "Five minutes counts"
    assert draft.behaviour.text == "Walk ten minutes after lunch"


@pytest.mark.asyncio
async def test_another_users_review_is_invisible(db, sample_user):
    from app.core.models import User

    other = User(email="review-other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()

    today = await user_today(db, sample_user.id)
    week_start = _default_review_week(today)
    await _walk_to_step_four(db, sample_user.id, week_start)

    other_draft = await current_review(db, other.id)

    assert other_draft.id != (await current_review(db, sample_user.id)).id
    assert other_draft.step == 1
    assert other_draft.change is None


@pytest.mark.asyncio
async def test_a_silent_week_is_said_plainly(db, sample_user):
    today = await user_today(db, sample_user.id)
    week_start = _default_review_week(today)

    draft = await current_review(db, sample_user.id, week_start=week_start)

    assert draft.numbers.planned == 0
    assert draft.pattern.sample_size == 0
    assert "Nothing was planned" in draft.pattern.statement
    # Steps still answerable: an empty week is not a dead end.
    await answer_step(db, sample_user.id, week_start, 1, {})
    await answer_step(db, sample_user.id, week_start, 2, {})


@pytest.mark.asyncio
async def test_the_series_uses_a_real_planner_recurrence(db, sample_user):
    """The behaviour is an ordinary series, not a hand-rolled second object."""
    today = await user_today(db, sample_user.id)
    week_start = _default_review_week(today)
    await _walk_to_step_four(db, sample_user.id, week_start)

    series = (await db.execute(select(SlotSeries))).scalars().one()

    assert series.freq == "weekly"
    assert series.dow_mask == "M------"  # Monday only
    assert series.start_time == time(9, 0)
    assert series.duration_minutes == 30


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2026, 10, 19), date(2026, 10, 12)),  # Monday: last week
        (date(2026, 10, 21), date(2026, 10, 12)),  # midweek
        (date(2026, 10, 24), date(2026, 10, 12)),  # Saturday
        (date(2026, 10, 25), date(2026, 10, 19)),  # Sunday: the weekly moment
        (date(2026, 10, 26), date(2026, 10, 19)),  # Monday after: the same week
    ],
)
def test_the_default_week_is_the_week_being_reviewed(today, expected):
    """Sunday reviews the week ending that day; every other day reviews last week."""
    assert _default_review_week(today) == expected


@pytest.mark.asyncio
async def test_reading_the_review_never_creates_a_draft(db, sample_user):
    """The journal read must not conjure a review the user never started."""
    assert await read_review(db, sample_user.id) is None

    rows = (await db.execute(select(CoachWeeklyReview))).scalars().all()
    assert rows == []


@pytest.mark.asyncio
async def test_reading_returns_the_started_draft(db, sample_user):
    started = await current_review(db, sample_user.id)

    draft = await read_review(db, sample_user.id)

    assert draft is not None
    assert draft.id == started.id
    assert draft.step == 1
