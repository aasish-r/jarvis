"""Check-back delivery (#183): an overdue task surfaces once, in the bell.

The bell only pulls (Ruling 20). Staging a check-back writes one `Suggestion`
and the deterministic signal/telemetry bookkeeping around it — never a
`Notification` and never a conversation message. These tests pin the who-is-due
read (open, overdue tasks), one-per-day, the pending cap, the ignore → decay →
suppression loop, the delivery events, skip/snooze, and the no-interruption
rule.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.models import User
from app.domains.coaching.delivery_models import (
    DELIVERY_EVENTS,
    CoachingDeliveryEvent,
    record_delivery_event,
)
from app.domains.coaching.models import CoachingSignalState
from app.domains.conversation.models import Conversation, Message
from app.domains.notifications.models import Notification
from app.domains.suggestions import check_backs
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions.models import Suggestion
from app.domains.suggestions.service import dismiss_suggestion
from app.domains.tasks.models import Task

TODAY = date(2026, 10, 20)  # Tuesday


async def _task(
    db,
    user_id: str,
    *,
    due_date: date | None = None,
    title: str = "Run twice this week",
    status: str = "confirmed",
    deleted_at: datetime | None = None,
) -> Task:
    """An open task that was due the day before ``TODAY`` unless overridden."""
    task = Task(
        user_id=user_id,
        title=title,
        due_date=due_date if due_date is not None else TODAY - timedelta(days=1),
        status=status,
        deleted_at=deleted_at,
    )
    db.add(task)
    await db.flush()
    return task


async def _suggestions(db, user_id: str) -> list[Suggestion]:
    result = await db.execute(select(Suggestion).where(Suggestion.user_id == user_id))
    return list(result.scalars().all())


async def _events(db, user_id: str, event: str | None = None) -> list[CoachingDeliveryEvent]:
    stmt = select(CoachingDeliveryEvent).where(CoachingDeliveryEvent.user_id == user_id)
    if event is not None:
        stmt = stmt.where(CoachingDeliveryEvent.event == event)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def _state(db, user_id: str, task_id: str) -> CoachingSignalState:
    result = await db.execute(
        select(CoachingSignalState).where(
            CoachingSignalState.user_id == user_id,
            CoachingSignalState.kind == "task_overdue",
            CoachingSignalState.ref_id == task_id,
        )
    )
    return result.scalar_one()


def _rewind_raise(state: CoachingSignalState) -> None:
    """Pretend the last raise was two days ago so the one-day cooldown has elapsed."""
    assert state.last_raised_at is not None
    state.last_raised_at = state.last_raised_at - timedelta(days=2)


@pytest.fixture
async def other_user(db):
    user = User(email="other-check-back@e.com", password_hash="x", name="Other")
    db.add(user)
    await db.flush()
    return user


@pytest.mark.asyncio
async def test_an_overdue_task_is_staged_once_as_a_priority_bell_item(db, sample_user):
    task = await _task(db, sample_user.id)

    suggestion = await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY)

    assert suggestion is not None
    assert suggestion.type == coaching_suggestions.COACHING_CHECK_BACK
    assert suggestion.status == "pending"
    assert suggestion.body_text == "You said “Run twice this week”. How did it go?"
    parsed = suggestion.parsed_data
    assert parsed["task_id"] == task.id
    assert parsed["signal_kind"] == "task_overdue"
    assert parsed["due_at"] == (TODAY - timedelta(days=1)).isoformat()
    assert parsed["allowed_outcomes"] == ["done", "moved", "dropped"]
    assert parsed["one_tap_done"] is True
    # Instant tier + bell-only directive: a priority bell item, never a push.
    assert parsed["delivery"] == "priority_bell"
    # A check-back is stale the day after it is raised.
    assert parsed["expires_at"] == TODAY.isoformat()

    sent = await _events(db, sample_user.id, "sent")
    assert [(row.kind, row.ref_type, row.ref_id) for row in sent] == [
        ("task_overdue", "task", task.id)
    ]
    state = await _state(db, sample_user.id, task.id)
    assert state.raised_count == 1
    assert state.last_raised_at is not None


@pytest.mark.asyncio
async def test_a_second_run_on_the_same_day_stages_nothing(db, sample_user):
    await _task(db, sample_user.id)

    first = await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY)
    second = await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY)

    assert first is not None
    assert second is None
    assert len(await _suggestions(db, sample_user.id)) == 1
    assert len(await _events(db, sample_user.id, "sent")) == 1
    assert (await _suggestions(db, sample_user.id))[0].parsed_data["task_id"] == (
        first.parsed_data["task_id"]
    )


@pytest.mark.asyncio
async def test_a_task_is_asked_about_only_after_its_due_date_passes(db, sample_user):
    await _task(db, sample_user.id, due_date=TODAY, title="Due today")
    await _task(db, sample_user.id, due_date=TODAY + timedelta(days=3), title="Due later")

    assert await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY) is None
    assert await _suggestions(db, sample_user.id) == []
    assert await _events(db, sample_user.id) == []


@pytest.mark.asyncio
async def test_done_skipped_and_deleted_tasks_are_never_staged(db, sample_user):
    await _task(db, sample_user.id, status="done", title="Done")
    await _task(db, sample_user.id, status="skipped", title="Skipped")
    await _task(
        db,
        sample_user.id,
        title="Deleted",
        deleted_at=datetime(2026, 10, 19, 9, 0),
    )

    assert await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY) is None
    assert await _suggestions(db, sample_user.id) == []
    assert await _events(db, sample_user.id, "sent") == []


@pytest.mark.asyncio
async def test_the_task_overdue_longest_is_the_one_raised(db, sample_user):
    older = await _task(
        db,
        sample_user.id,
        due_date=TODAY - timedelta(days=3),
        title="Call the dentist",
    )
    await _task(db, sample_user.id, due_date=TODAY - timedelta(days=1), title="Run twice")

    suggestion = await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY)

    assert suggestion is not None
    assert suggestion.parsed_data["task_id"] == older.id
    assert len(await _suggestions(db, sample_user.id)) == 1


@pytest.mark.asyncio
async def test_the_pending_cap_is_respected(db, sample_user):
    for index in range(coaching_suggestions.MAX_PENDING_COACHING):
        created = await coaching_suggestions.create_coaching_offer(
            db,
            sample_user.id,
            signal_kind="plan_offer",
            ref_type="goal",
            ref_id=f"goal-{index}",
            what="offer",
            body_text=f"Offer {index}?",
            today=TODAY,
        )
        assert created is not None
    task = await _task(db, sample_user.id)

    assert await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY) is None
    assert await _events(db, sample_user.id, "sent") == []
    states = await db.execute(
        select(CoachingSignalState).where(
            CoachingSignalState.user_id == sample_user.id,
            CoachingSignalState.ref_id == task.id,
        )
    )
    assert states.scalars().all() == []


@pytest.mark.asyncio
async def test_staging_writes_no_notification_and_never_seeds_a_message(db, sample_user):
    await _task(db, sample_user.id)

    await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY)

    assert (await db.execute(select(Notification))).scalars().all() == []
    assert (await db.execute(select(Message))).scalars().all() == []
    assert (await db.execute(select(Conversation))).scalars().all() == []


@pytest.mark.asyncio
async def test_two_ignores_suppress_the_check_and_stop_the_raises(db, sample_user):
    task = await _task(db, sample_user.id)

    first = await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY)
    assert first is not None
    await dismiss_suggestion(db, first)

    state = await _state(db, sample_user.id, task.id)
    assert state.last_outcome == "ignored"
    assert state.suppressed_until is None
    assert len(await _events(db, sample_user.id, "ignored")) == 1
    # Dismissing is not resolving: the task is untouched.
    assert task.status == "confirmed"

    # The next local day: the cooldown has elapsed and the task is still open.
    _rewind_raise(state)
    second = await check_backs.stage_due_check_backs(
        db, sample_user.id, today=TODAY + timedelta(days=1)
    )
    assert second is not None
    # One ignore demotes the instant tier; a check-back has no digest home, so
    # it waits as an ordinary bell item instead.
    assert second.parsed_data["delivery"] == "bell"

    await dismiss_suggestion(db, second)

    state = await _state(db, sample_user.id, task.id)
    assert state.last_outcome == "ignored"
    assert state.suppressed_until is not None
    assert len(await _events(db, sample_user.id, "ignored")) == 2

    # Two ignores silence the coach for 30 days: the task stays open, but no
    # third bell item is raised.
    _rewind_raise(state)
    assert (
        await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY + timedelta(days=2))
        is None
    )
    assert len(await _suggestions(db, sample_user.id)) == 2
    assert task.status == "confirmed"


@pytest.mark.asyncio
async def test_dismissing_a_resolved_task_is_not_an_ignore(db, sample_user):
    task = await _task(db, sample_user.id)
    suggestion = await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY)
    assert suggestion is not None

    task.status = "done"
    await db.flush()
    await dismiss_suggestion(db, suggestion)

    assert await _events(db, sample_user.id, "ignored") == []
    state = await _state(db, sample_user.id, task.id)
    assert state.last_outcome is None


@pytest.mark.asyncio
async def test_skipping_snoozes_the_check_without_touching_the_task(db, sample_user):
    task = await _task(db, sample_user.id)
    suggestion = await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY)
    assert suggestion is not None

    until = await check_backs.skip_check_back(db, sample_user.id, suggestion, today=TODAY)

    assert suggestion.status == "dismissed"
    assert task.status == "confirmed"
    state = await _state(db, sample_user.id, task.id)
    assert state.suppressed_until is not None
    assert state.last_outcome is None
    skipped = await _events(db, sample_user.id, "skipped")
    assert [(row.kind, row.ref_type, row.ref_id) for row in skipped] == [
        ("task_overdue", "task", task.id)
    ]
    assert datetime.fromisoformat(until).tzinfo is not None


@pytest.mark.asyncio
async def test_staging_for_all_users_counts_only_new_raises(db, sample_user, other_user):
    await _task(db, sample_user.id, title="Run twice this week")
    await _task(db, other_user.id, title="Call the dentist")
    await _task(
        db,
        sample_user.id,
        due_date=TODAY + timedelta(days=4),
        title="Later",
    )

    assert await check_backs.stage_due_check_backs_for_all_users(db, today=TODAY) == 2
    assert await check_backs.stage_due_check_backs_for_all_users(db, today=TODAY) == 0
    assert len(await _suggestions(db, sample_user.id)) == 1
    assert len(await _suggestions(db, other_user.id)) == 1


@pytest.mark.asyncio
async def test_delivery_event_helper_validates_and_declares_the_effect(db, sample_user):
    from app.core.effects import current_effects, drain_effects

    drain_effects()
    row = await record_delivery_event(
        db, sample_user.id, kind="task_overdue", event="sent", ref_type="task", ref_id="task-1"
    )
    assert row.event == "sent"
    assert "coaching" in current_effects()
    assert "sent" in DELIVERY_EVENTS

    with pytest.raises(ValueError, match="Unknown coaching delivery event"):
        await record_delivery_event(db, sample_user.id, kind="task_overdue", event="pushed")


def test_check_back_surface_keeps_an_ignored_item_in_the_bell():
    from app.domains.coaching.delivery import compute_delivery
    from app.domains.coaching.signals import (
        COOLDOWN_DUE_TASK,
        PRIORITY_DUE_TASK,
        TASK_OVERDUE_SIGNAL_KIND,
        Signal,
    )

    signal = Signal(
        kind=TASK_OVERDUE_SIGNAL_KIND,
        priority=PRIORITY_DUE_TASK,
        severity="info",
        sample_size=1,
        minimum=1,
        statement="Run twice",
        question="How did it go?",
        cooldown=COOLDOWN_DUE_TASK,
        ref_type="task",
        ref_id="t",
    )
    ignored = CoachingSignalState(
        user_id="u",
        kind=TASK_OVERDUE_SIGNAL_KIND,
        ref_type="task",
        ref_id="t",
        last_outcome="ignored",
        last_raised_at=datetime(2026, 10, 19, 9, 0),
    )

    assert check_backs.check_back_surface(compute_delivery(signal)) == "priority_bell"
    assert check_backs.check_back_surface(compute_delivery(signal, ignored)) == "bell"
