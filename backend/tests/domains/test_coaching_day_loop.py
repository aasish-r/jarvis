"""The day loop (#182): dispositions, the day's items, and plan vs actual.

The auto-miss sweep already flips forgotten blocks; this file pins what happens
*after* that guess — every item gets an explicit done/moved/dropped with one of
the eight reasons, the write reaches the owning domain's own service, and the
reconciliation reads nothing the user did not record.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.domains.coaching import commitments as commitments_service
from app.domains.coaching.context import CoachContext
from app.domains.coaching.disposition_models import CoachingDisposition
from app.domains.coaching.dispositions import (
    list_day_items,
    plan_vs_actual,
    set_disposition,
    unresolved_day_items,
)
from app.domains.coaching.models import Commitment
from app.domains.coaching.reads import SIGNAL_READS
from app.domains.coaching.reasons import REASONS, CommitmentReason
from app.domains.coaching.service import record_signal_raised, select_signal
from app.domains.gcal.models import GCalBusyDay, GCalBusyInterval, GCalConnection
from app.domains.planner.models import TimeBlock
from app.domains.planner.service import sweep_auto_missed
from app.domains.settings.service import get_or_create, update_settings
from app.domains.tasks.models import Task

IST = ZoneInfo("Asia/Kolkata")
TODAY = date(2026, 10, 20)
YESTERDAY = TODAY - timedelta(days=1)
# The comparison instant for signal tests: midday in the user's local day.
NOW = datetime(2026, 10, 20, 6, 30, tzinfo=UTC)


# --- helpers -----------------------------------------------------------------


def _local(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=IST)


def _block(
    user_id: str,
    *,
    day: date = TODAY,
    hour: int = 9,
    minutes: int = 45,
    status: str = "planned",
    block_type: str = "focus",
    title: str = "Deep work",
) -> TimeBlock:
    start = _local(day, hour)
    return TimeBlock(
        user_id=user_id,
        title=title,
        block_type=block_type,
        source="manual",
        starts_at=start.astimezone(UTC),
        ends_at=(start + timedelta(minutes=minutes)).astimezone(UTC),
        status=status,
    )


def _task(
    user_id: str,
    *,
    day: date | None = TODAY,
    status: str = "confirmed",
    title: str = "Write the report",
    estimated_minutes: int | None = 30,
) -> Task:
    task = Task(
        user_id=user_id,
        title=title,
        status=status,
        scheduled_date=day,
        estimated_minutes=estimated_minutes,
    )
    return task


async def _commitment(
    db,
    user_id: str,
    *,
    due: date = TODAY,
    what: str = "Run twice this week",
) -> Commitment:
    return await commitments_service.create_commitment(
        db, user_id, what=what, due_at=due, today=TODAY
    )


async def _dispositions(db, user_id: str) -> list[CoachingDisposition]:
    result = await db.execute(
        select(CoachingDisposition).where(CoachingDisposition.user_id == user_id)
    )
    return list(result.scalars().all())


async def _seed_calendar(
    db,
    user_id: str,
    busy: dict[date, list[tuple[datetime, datetime]]],
    *,
    connected: bool = True,
) -> None:
    """Write a fresh calendar cache (or nothing at all) for some local days."""
    if not connected:
        return
    stamp = datetime.now(UTC).replace(tzinfo=None)
    db.add(
        GCalConnection(
            user_id=user_id,
            email="u@example.com",
            refresh_token_encrypted=b"encrypted",
            status="active",
            cache_synced_at=stamp,
        )
    )
    for local_date, intervals in busy.items():
        db.add(
            GCalBusyDay(
                user_id=user_id,
                local_date=local_date,
                timezone=str(IST),
                busy_seconds=sum(int((end - start).total_seconds()) for start, end in intervals),
                event_count=len(intervals),
                synced_at=stamp,
            )
        )
        for index, (start, end) in enumerate(intervals):
            db.add(
                GCalBusyInterval(
                    user_id=user_id,
                    local_date=local_date,
                    starts_at=start.astimezone(UTC).replace(tzinfo=None),
                    ends_at=end.astimezone(UTC).replace(tzinfo=None),
                    all_day=False,
                    source_calendar_id="primary",
                    source_event_id=f"evt-{local_date.isoformat()}-{index}",
                )
            )
    await db.flush()


def _ctx(db, user, *, today: date = TODAY) -> CoachContext:
    return CoachContext(db=db, user_id=user.id, today=today, tz=IST)


# --- the day's items ---------------------------------------------------------


async def test_list_day_items_collects_blocks_tasks_and_commitments(db, sample_user):
    block = _block(sample_user.id)
    task = _task(sample_user.id)
    commitment = await _commitment(db, sample_user.id)
    # Noise that must not be part of today's loop.
    other_day = _block(sample_user.id, day=TODAY + timedelta(days=1), title="Tomorrow")
    deleted = _task(sample_user.id, title="Deleted")
    deleted.deleted_at = datetime.now(UTC).replace(tzinfo=None)
    skipped = _task(sample_user.id, status="skipped", title="Skipped")
    break_block = _block(sample_user.id, block_type="break", title="Lunch")
    db.add_all([block, task, other_day, deleted, skipped, break_block])
    await db.flush()

    items = await list_day_items(db, sample_user.id, TODAY)

    ids = {(item.ref_type, item.ref_id) for item in items}
    assert ("time_block", block.id) in ids
    assert ("task", task.id) in ids
    assert ("commitment", commitment.id) in ids
    assert not {other_day.id, deleted.id, skipped.id, break_block.id} & {
        item.ref_id for item in items
    }
    by_id = {item.ref_id: item for item in items}
    assert by_id[block.id].status == "planned"
    assert by_id[block.id].minutes == 45
    assert by_id[task.id].status == "open"
    assert by_id[task.id].minutes == 30
    assert by_id[commitment.id].status == "open"


async def test_missed_block_status_is_surfaced_as_missed(db, sample_user):
    block = _block(sample_user.id, status="missed")
    db.add(block)
    await db.flush()

    items = await list_day_items(db, sample_user.id, TODAY)

    assert [item.status for item in items] == ["missed"]


# --- disposition validation --------------------------------------------------


@pytest.mark.parametrize("status", ["moved", "dropped"])
async def test_a_reason_is_required_for_moved_and_dropped(db, sample_user, status):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="reason"):
        await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status=status,
            reason=None,
        )
    assert await _dispositions(db, sample_user.id) == []


async def test_done_is_one_tap_and_needs_no_reason(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    disposition = await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="done",
        reason=None,
    )
    assert disposition.status == "done"
    assert disposition.reason is None


async def test_a_reason_off_the_taxonomy_is_rejected(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="Unknown coaching reason"):
        await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status="done",
            reason="too-ambitious",
        )


async def test_all_eight_reasons_are_accepted(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    for reason in REASONS:
        disposition = await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status="done",
            reason=reason,
        )
        assert disposition.reason == reason
    assert len(REASONS) == 8
    assert len(await _dispositions(db, sample_user.id)) == 1


async def test_disposition_is_scoped_to_the_owner(db, sample_user):
    from app.core.models import User

    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    block = _block(other.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="not found"):
        await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status="done",
            reason="capacity",
        )
    assert await _dispositions(db, sample_user.id) == []


async def test_disposition_must_match_the_day_it_is_given(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="not on"):
        await set_disposition(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            status="done",
            reason="capacity",
            day=YESTERDAY,
        )


# --- the write reaches the owning domain ------------------------------------


async def test_done_completes_the_linked_block(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    disposition = await set_disposition(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, status="done", reason="no-cue"
    )

    assert block.status == "done"
    assert disposition.status == "done"
    assert (disposition.ref_type, disposition.ref_id) == ("time_block", block.id)


async def test_done_completes_the_linked_task(db, sample_user):
    task = _task(sample_user.id)
    db.add(task)
    await db.flush()

    await set_disposition(
        db, sample_user.id, ref_type="task", ref_id=task.id, status="done", reason="unclear"
    )

    assert task.status == "done"
    assert task.completed_at is not None


async def test_done_keeps_the_linked_commitment(db, sample_user):
    commitment = await _commitment(db, sample_user.id)

    await set_disposition(
        db,
        sample_user.id,
        ref_type="commitment",
        ref_id=commitment.id,
        status="done",
        reason="capacity",
    )

    assert commitment.status == "kept"
    assert commitment.reason is None


async def test_moved_resolves_the_commitment_with_the_reason(db, sample_user):
    commitment = await _commitment(db, sample_user.id)

    disposition = await set_disposition(
        db,
        sample_user.id,
        ref_type="commitment",
        ref_id=commitment.id,
        status="moved",
        reason=CommitmentReason.capacity,
        note="work ran late",
    )

    assert commitment.status == "moved"
    assert commitment.reason == "capacity"
    assert commitment.note == "work ran late"
    assert disposition.reason == "capacity"


async def test_dropped_cancels_a_planned_block(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="dropped",
        reason="no-longer-matters",
        note="not needed any more",
    )

    assert block.status == "cancelled"
    assert block.cancellation_reason == "not needed any more"


async def test_a_disposition_is_one_row_per_item(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    first = await set_disposition(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, status="done", reason="no-cue"
    )
    second = await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="done",
        reason="capacity",
    )

    assert first.id == second.id
    rows = await _dispositions(db, sample_user.id)
    assert len(rows) == 1
    assert rows[0].reason == "capacity"


async def test_repeating_the_same_disposition_writes_nothing_new(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()
    first = await set_disposition(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, status="done", reason="no-cue"
    )

    again = await set_disposition(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, status="done", reason="no-cue"
    )

    assert again is first
    assert again.resolved_at == first.resolved_at


async def test_the_auto_miss_sweep_creates_no_disposition(db, sample_user):
    """The sweep is state, not resolution: the day loop still has to ask."""
    block = _block(sample_user.id, day=YESTERDAY, hour=9)
    db.add(block)
    await db.flush()

    flipped = await sweep_auto_missed(db, now=datetime(2026, 10, 19, 23, 0))

    assert flipped == 1
    assert block.status == "missed"
    assert await _dispositions(db, sample_user.id) == []
    assert [item.ref_id for item in await unresolved_day_items(db, sample_user.id, YESTERDAY)] == [
        block.id
    ]


# --- the unresolved set ------------------------------------------------------


async def test_unresolved_excludes_disposed_and_done_items(db, sample_user):
    done_block = _block(sample_user.id, hour=9, status="done", title="Done block")
    disposed = _block(sample_user.id, hour=11, status="missed", title="Disposed block")
    open_task = _task(sample_user.id, title="Still open")
    done_task = _task(sample_user.id, status="done", title="Already done")
    kept = await _commitment(db, sample_user.id, what="Kept promise")
    await commitments_service.resolve_commitment(db, sample_user.id, kept.id, status="kept")
    db.add_all([done_block, disposed, open_task, done_task])
    await db.flush()
    await set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=disposed.id,
        status="moved",
        reason="capacity",
    )

    unresolved = await unresolved_day_items(db, sample_user.id, TODAY)

    assert [item.ref_id for item in unresolved] == [open_task.id]
    assert done_block.id not in {item.ref_id for item in unresolved}


# --- plan vs actual ----------------------------------------------------------


async def test_plan_vs_actual_reports_planned_and_away_minutes(db, sample_user):
    db.add(_block(sample_user.id, hour=9, minutes=45))
    await _seed_calendar(
        db, sample_user.id, {TODAY: [(_local(TODAY, 9, 10), _local(TODAY, 9, 32))]}
    )

    report = await plan_vs_actual(db, sample_user.id, TODAY)

    assert report.planned_minutes == 45
    assert report.away_minutes == 22
    assert report.away_of_planned_label == "away 22 of 45"
    assert report.planned_items == 1
    assert report.unresolved_items == 1
    assert "focused" not in report.away_of_planned_label.lower()
    assert "attention" not in report.away_of_planned_label.lower()


async def test_away_is_zero_when_the_calendar_is_unknown(db, sample_user):
    db.add(_block(sample_user.id))
    await db.flush()

    report = await plan_vs_actual(db, sample_user.id, TODAY)

    assert report.planned_minutes == 45
    assert report.away_minutes == 0
    assert report.away_of_planned_label == "away 0 of 45"


async def test_away_counts_outside_meetings_not_only_inside_them(db, sample_user):
    db.add(_block(sample_user.id, hour=9, minutes=45))
    await _seed_calendar(
        db,
        sample_user.id,
        {
            TODAY: [
                (_local(TODAY, 8, 30), _local(TODAY, 9, 15)),
                (_local(TODAY, 10, 0), _local(TODAY, 10, 30)),
            ]
        },
    )

    report = await plan_vs_actual(db, sample_user.id, TODAY)

    # Only 15 minutes of the 8:30 meeting fall inside the 9:00–9:45 block.
    assert report.away_minutes == 15


async def test_overlapping_meetings_are_not_double_counted(db, sample_user):
    db.add(_block(sample_user.id, hour=9, minutes=45))
    await _seed_calendar(
        db,
        sample_user.id,
        {
            TODAY: [
                (_local(TODAY, 9), _local(TODAY, 9, 15)),
                (_local(TODAY, 9, 10), _local(TODAY, 9, 20)),
            ]
        },
    )

    report = await plan_vs_actual(db, sample_user.id, TODAY)

    assert report.away_minutes == 20


async def test_cancelled_blocks_are_not_planned_minutes(db, sample_user):
    db.add(_block(sample_user.id, hour=9, minutes=45, status="cancelled"))
    db.add(_block(sample_user.id, hour=11, minutes=30))

    report = await plan_vs_actual(db, sample_user.id, TODAY)

    assert report.planned_minutes == 30
    assert report.planned_items == 1


async def test_done_items_are_counted_as_done(db, sample_user):
    block = _block(sample_user.id, status="done")
    db.add(block)
    await db.flush()
    await set_disposition(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, status="done", reason="no-cue"
    )

    report = await plan_vs_actual(db, sample_user.id, TODAY)

    assert report.done_items == 1
    assert report.unresolved_items == 0


# --- the day-loop signal -----------------------------------------------------


async def _push_level(db, user_id: str, level: int) -> None:
    settings = await get_or_create(db, user_id)
    settings.push_level = level
    await db.flush()


async def _consent(db, user_id: str, **families: bool) -> None:
    settings = await get_or_create(db, user_id)
    await update_settings(db, settings, {"coach_sources": families})


async def _missed_yesterday(db, user_id: str, count: int) -> None:
    db.add_all(
        [
            _block(user_id, day=YESTERDAY, hour=9 + index, status="missed", title=f"Missed {index}")
            for index in range(count)
        ]
    )
    await db.flush()


async def test_unclosed_day_read_states_the_real_count(db, sample_user):
    await _missed_yesterday(db, sample_user.id, 3)
    from app.domains.coaching.day_loop import unclosed_day_read

    signals = await unclosed_day_read(_ctx(db, sample_user))

    assert len(signals) == 1
    signal = signals[0]
    assert signal.kind == "day_unclosed"
    assert signal.sample_size == 3
    assert signal.minimum == 1
    assert signal.statement == "3 things from yesterday are still open."
    assert signal.question == "Do you want to close the day?"
    assert signal.due_at == TODAY
    assert signal.ref_type is None and signal.ref_id is None


async def test_unclosed_day_read_says_one_thing_for_one_item(db, sample_user):
    await _missed_yesterday(db, sample_user.id, 1)
    from app.domains.coaching.day_loop import unclosed_day_read

    signal = (await unclosed_day_read(_ctx(db, sample_user)))[0]

    assert signal.sample_size == 1
    assert signal.statement == "1 thing from yesterday is still open."


async def test_yesterday_with_nothing_open_is_silent(db, sample_user):
    db.add(_block(sample_user.id, day=YESTERDAY, status="done"))
    await db.flush()
    from app.domains.coaching.day_loop import unclosed_day_read

    assert await unclosed_day_read(_ctx(db, sample_user)) == ()


async def test_today_is_not_the_day_loop(db, sample_user):
    """Only the most recent completed day is reviewed; today is still in flight."""
    await _missed_yesterday(db, sample_user.id, 2)
    db.add(_block(sample_user.id, day=TODAY, status="missed"))
    await db.flush()
    from app.domains.coaching.day_loop import unclosed_day_read

    signal = (await unclosed_day_read(_ctx(db, sample_user)))[0]

    assert signal.sample_size == 2


async def test_consent_off_silences_the_day_loop(db, sample_user):
    await _missed_yesterday(db, sample_user.id, 2)
    await _consent(db, sample_user.id, calendar_timetable=False)
    from app.domains.coaching.day_loop import unclosed_day_read

    assert await unclosed_day_read(_ctx(db, sample_user)) == ()


async def test_push_level_one_silences_the_day_loop(db, sample_user):
    await _missed_yesterday(db, sample_user.id, 2)
    await _push_level(db, sample_user.id, 1)
    from app.domains.coaching.day_loop import unclosed_day_read

    assert await unclosed_day_read(_ctx(db, sample_user)) == ()


async def test_the_day_loop_asks_once_per_day(db, sample_user):
    await _missed_yesterday(db, sample_user.id, 2)
    from app.domains.coaching.day_loop import unclosed_day_read

    ctx = _ctx(db, sample_user)
    first = await select_signal(ctx, reads=(unclosed_day_read,), now=NOW)
    assert first is not None
    await record_signal_raised(db, sample_user.id, first, now=NOW)

    assert (
        await select_signal(ctx, reads=(unclosed_day_read,), now=NOW + timedelta(hours=2)) is None
    )
    assert (
        await select_signal(ctx, reads=(unclosed_day_read,), now=NOW + timedelta(days=2))
        is not None
    )


def test_the_day_loop_read_is_registered():
    from app.domains.coaching.day_loop import unclosed_day_read

    assert unclosed_day_read in SIGNAL_READS
