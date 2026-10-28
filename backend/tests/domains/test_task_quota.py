"""T1 (#273): the quota cadence — model, derived period read and immunity rules.

A quota ("3 times a week, any day") is a cadence on the ordinary ``TaskSeries``
anchor: it derives no dates, writes no row until the user logs one, and its
period status is derived from the completion rows. These tests pin the pure
period arithmetic and labels, the derived read (including the target snapshot),
and the two safety rules that keep a quota honest: the materializer never
creates its rows and the Missed rule never closes its completions.
"""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.domains.tasks.auto_skip import auto_skip_missed_occurrences
from app.domains.tasks.materialization import materialize_occurrences
from app.domains.tasks.models import Task, TaskSeries
from app.domains.tasks.quota import (
    CADENCE_QUOTA,
    PERIOD_MONTH,
    QuotaStatus,
    is_quota_series,
    quota_label,
    quota_period_span,
    quota_statuses,
    target_snapshot,
    validate_quota,
)
from app.domains.tasks.service import defer_task

# A fixed mid-week Thursday, so the period has elapsed and future days.
TODAY = date(2026, 10, 22)  # Thursday
WEEK_START = date(2026, 10, 19)  # Monday
WEEK_END = date(2026, 10, 26)  # exclusive
WEEK = [WEEK_START + timedelta(days=offset) for offset in range(7)]


def _status(done: int, target: int = 3) -> QuotaStatus:
    return QuotaStatus(
        series_id="series-1",
        title="Work out",
        goal_id=None,
        target=target,
        done=done,
        period="week",
        period_start=WEEK_START,
        period_end=WEEK_END,
    )


async def _quota_series(db, user_id, **fields) -> TaskSeries:
    defaults = {
        "user_id": user_id,
        "title": "Work out",
        "freq": "weekly",
        "interval": 1,
        "start_date": WEEK_START,
        "cadence": CADENCE_QUOTA,
        "period": "week",
        "target_count": 3,
    }
    defaults.update(fields)
    series = TaskSeries(**defaults)
    db.add(series)
    await db.flush()
    return series


async def _completion(db, user_id, series, day: date, *, target: int | None = 3, **fields) -> Task:
    task = Task(
        user_id=user_id,
        title=series.title,
        status="done",
        scheduled_date=day,
        series_id=series.id,
        completed_at=fields.pop("completed_at", None),
        quota_target=target,
        **fields,
    )
    db.add(task)
    await db.flush()
    return task


# --- Pure period arithmetic and labels ---------------------------------------


def test_week_period_is_the_monday_anchored_local_week():
    assert quota_period_span(TODAY) == (WEEK_START, WEEK_END)


def test_sunday_belongs_to_the_week_that_started_monday():
    sunday = WEEK[6]
    assert quota_period_span(sunday) == (WEEK_START, WEEK_END)


def test_an_unknown_period_is_rejected():
    with pytest.raises(ValueError):
        quota_period_span(TODAY, period="quarter")


def test_a_month_period_is_the_local_calendar_month():
    assert quota_period_span(date(2026, 10, 22), period=PERIOD_MONTH) == (
        date(2026, 10, 1),
        date(2026, 11, 1),
    )
    # December rolls the year, and the first/last day belong to the month.
    assert quota_period_span(date(2026, 12, 1), period=PERIOD_MONTH) == (
        date(2026, 12, 1),
        date(2027, 1, 1),
    )
    assert quota_period_span(date(2026, 12, 31), period=PERIOD_MONTH) == (
        date(2026, 12, 1),
        date(2027, 1, 1),
    )


def test_label_states_the_quota_as_a_cadence_not_a_count_in_the_title():
    assert quota_label(3) == "3 times a week"
    assert quota_label(1) == "1 time a week"
    assert quota_label(3, PERIOD_MONTH) == "3 times a month"
    assert quota_label(1, PERIOD_MONTH) == "1 time a month"


def test_progress_label_states_the_act_when_a_target_is_exceeded():
    assert _status(0).progress_label == "0 of 3 this week · 3 left"
    assert _status(2).progress_label == "2 of 3 this week · 1 left"
    assert _status(3).progress_label == "3 of 3 this week"
    assert _status(4).progress_label == "4 done this week"
    assert _status(4).remaining == 0
    assert _status(4).met is True


def test_a_monthly_progress_label_says_month_never_week():
    status = QuotaStatus(
        series_id="series-1",
        title="Work out",
        goal_id=None,
        target=3,
        done=2,
        period=PERIOD_MONTH,
        period_start=date(2026, 10, 1),
        period_end=date(2026, 11, 1),
    )
    assert status.progress_label == "2 of 3 this month · 1 left"
    assert quota_label(status.target, status.period) == "3 times a month"


def test_a_series_from_another_cadence_is_not_a_quota():
    series = TaskSeries(cadence="date_set")
    assert is_quota_series(series) is False
    assert is_quota_series(None) is False


def test_validate_quota_requires_a_period_a_target_and_a_sane_count():
    assert validate_quota(cadence="quota", period=None, target_count=3) == ("week", 3)
    with pytest.raises(ValueError):
        validate_quota(cadence="quota", period=None, target_count=None)
    with pytest.raises(ValueError):
        validate_quota(cadence="quota", period="week", target_count=0)
    with pytest.raises(ValueError):
        validate_quota(cadence="quota", period="week", target_count=8)
    with pytest.raises(ValueError):
        validate_quota(cadence="quota", period="quarter", target_count=3)
    # A date-set rule never carries quota fields.
    assert validate_quota(cadence="date_set", period="week", target_count=3) == (None, None)


def test_a_monthly_target_is_validated_against_its_own_bound():
    assert validate_quota(cadence="quota", period="month", target_count=8) == ("month", 8)
    assert validate_quota(cadence="quota", period="month", target_count=31) == ("month", 31)
    with pytest.raises(ValueError):
        validate_quota(cadence="quota", period="month", target_count=0)
    with pytest.raises(ValueError):
        validate_quota(cadence="quota", period="month", target_count=32)


# --- Derived period status ---------------------------------------------------


async def test_status_counts_done_rows_in_the_period(db, sample_user):
    user = sample_user
    series = await _quota_series(db, user.id)
    await _completion(db, user.id, series, WEEK[0])
    await _completion(db, user.id, series, WEEK[2])
    # A completion from the previous week is history, not this week's count.
    await _completion(db, user.id, series, WEEK_START - timedelta(days=1), target=2)

    [status] = await quota_statuses(db, user.id, day=TODAY)

    assert status.done == 2
    assert status.target == 3
    assert status.remaining == 1
    assert status.done_dates == (WEEK[0], WEEK[2])
    assert status.progress_label == "2 of 3 this week · 1 left"


async def test_soft_deleted_completions_do_not_count(db, sample_user):
    user = sample_user
    series = await _quota_series(db, user.id)
    await _completion(db, user.id, series, WEEK[0])
    deleted = await _completion(db, user.id, series, WEEK[1])
    deleted.deleted_at = deleted.created_at
    await db.flush()

    [status] = await quota_statuses(db, user.id, day=TODAY)

    assert status.done == 1


async def test_target_snapshot_preserves_a_past_weeks_denominator(db, sample_user):
    user = sample_user
    series = await _quota_series(db, user.id, target_count=3)
    await _completion(db, user.id, series, WEEK[0], target=3)
    # The target is raised after the week's first completion; the week it was
    # kept against keeps its own denominator.
    series.target_count = 5
    await db.flush()

    [status] = await quota_statuses(db, user.id, day=TODAY)

    assert status.target == 3
    assert status.progress_label == "1 of 3 this week · 2 left"


async def test_a_period_with_no_completions_reads_the_current_target(db, sample_user):
    user = sample_user
    await _quota_series(db, user.id, target_count=4)

    [status] = await quota_statuses(db, user.id, day=TODAY)

    assert (status.done, status.target) == (0, 4)
    assert status.progress_label == "0 of 4 this week · 4 left"


def test_target_snapshot_uses_the_first_completions_target():
    rows = [
        Task(id="b", scheduled_date=WEEK[3], quota_target=5),
        Task(id="a", scheduled_date=WEEK[1], quota_target=2),
    ]
    assert target_snapshot(rows, current_target=9) == 2
    assert target_snapshot([], current_target=9) == 9


async def test_the_board_read_can_hide_a_met_card_but_the_week_line_keeps_it(db, sample_user):
    user = sample_user
    series = await _quota_series(db, user.id, target_count=2)
    await _completion(db, user.id, series, WEEK[0], target=2)
    await _completion(db, user.id, series, WEEK[1], target=2)

    open_only = await quota_statuses(db, user.id, day=TODAY, include_met=False)
    everything = await quota_statuses(db, user.id, day=TODAY)

    assert open_only == []
    assert [status.progress_label for status in everything] == ["2 of 2 this week"]


async def test_a_stopped_or_not_yet_started_series_is_not_a_live_quota(db, sample_user):
    user = sample_user
    await _quota_series(db, user.id, ended_at=WEEK[0])
    await _quota_series(db, user.id, start_date=WEEK_END)
    await _quota_series(db, user.id, cadence="date_set")

    assert await quota_statuses(db, user.id, day=TODAY) == []


async def test_status_is_scoped_to_the_owner(db, sample_user):
    from app.core.models import User

    other_user = User(email="other@e.com", password_hash="x", name="Other")
    db.add(other_user)
    await db.flush()
    await _quota_series(db, other_user.id)
    await _quota_series(db, sample_user.id)
    assert len(await quota_statuses(db, other_user.id, day=TODAY)) == 1
    assert len(await quota_statuses(db, sample_user.id, day=TODAY)) == 1


# --- Immunity rules ----------------------------------------------------------


async def test_materializer_never_derives_a_row_for_a_quota(db, sample_user):
    user = sample_user
    series = await _quota_series(db, user.id, start_date=WEEK_START - timedelta(days=30))

    created = await materialize_occurrences(db, user.id)

    rows = (await db.execute(select(Task).where(Task.series_id == series.id))).scalars().all()
    assert created == 0
    assert rows == []


async def test_a_logged_completion_is_never_closed_as_missed(db, sample_user):
    user = sample_user
    series = await _quota_series(db, user.id)
    completion = await _completion(db, user.id, series, WEEK[0], target=3)

    await auto_skip_missed_occurrences(db, user.id)

    await db.refresh(completion)
    assert completion.status == "done"
    assert completion.auto_skipped_at is None


async def test_a_quota_completion_cannot_be_deferred(db, sample_user):
    user = sample_user
    series = await _quota_series(db, user.id)
    completion = await _completion(db, user.id, series, TODAY)

    with pytest.raises(ValueError, match="logged completion"):
        await defer_task(db, completion)


# --- Counted logs (T10 #310) -------------------------------------------------


async def test_a_counted_day_contributes_its_count_to_the_period(db, sample_user):
    user = sample_user
    series = await _quota_series(db, user.id)
    await _completion(db, user.id, series, WEEK[0], target=3, quota_count=2)
    # A legacy row written before the count column reads as one session.
    await _completion(db, user.id, series, WEEK[2], target=3)

    [status] = await quota_statuses(db, user.id, day=TODAY)

    assert status.done == 3
    assert status.remaining == 0
    assert status.progress_label == "3 of 3 this week"
    assert status.done_dates == (WEEK[0], WEEK[2])


async def test_two_sessions_in_one_day_are_still_one_row(db, sample_user):
    user = sample_user
    series = await _quota_series(db, user.id)
    await _completion(db, user.id, series, WEEK[0], target=3, quota_count=2)

    [status] = await quota_statuses(db, user.id, day=TODAY)

    assert status.done == 2
    assert status.done_dates == (WEEK[0],)


async def test_an_over_target_counted_week_states_the_act_not_the_ratio(db, sample_user):
    user = sample_user
    series = await _quota_series(db, user.id, target_count=3)
    await _completion(db, user.id, series, WEEK[0], target=3, quota_count=4)

    [status] = await quota_statuses(db, user.id, day=TODAY)

    assert status.done == 4
    assert status.progress_label == "4 done this week"


async def test_a_monthly_quota_counts_its_calendar_month(db, sample_user):
    user = sample_user
    series = await _quota_series(
        db, user.id, period="month", target_count=5, start_date=date(2026, 9, 1)
    )
    # Last day of September is history; the 1st and 31st of October are the month.
    await _completion(db, user.id, series, date(2026, 9, 30), target=5)
    await _completion(db, user.id, series, date(2026, 10, 1), target=5, quota_count=2)
    await _completion(db, user.id, series, date(2026, 10, 31), target=5)

    [status] = await quota_statuses(db, user.id, day=TODAY)

    assert status.period == "month"
    assert status.period_start == date(2026, 10, 1)
    assert status.period_end == date(2026, 11, 1)
    assert status.done == 3
    assert status.target == 5
    assert status.progress_label == "3 of 5 this month · 2 left"
