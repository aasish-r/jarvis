"""Check-back delivery (#183): a due promise surfaces once, in the bell.

The bell only pulls (Ruling 20). Staging a check-back writes one `Suggestion`
and the deterministic signal/telemetry bookkeeping around it — never a
`Notification` and never a conversation message. These tests pin the who-is-due
read, one-per-day, the pending cap, the ignore → decay → suppression loop, the
delivery events, and the no-interruption rule.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.models import User
from app.domains.coaching import commitments as commitments_service
from app.domains.coaching.delivery_models import (
    DELIVERY_EVENTS,
    CoachingDeliveryEvent,
    record_delivery_event,
)
from app.domains.coaching.models import CoachingSignalState
from app.domains.coaching.reasons import CommitmentReason, CommitmentStatus
from app.domains.conversation.models import Conversation, Message
from app.domains.notifications.models import Notification
from app.domains.suggestions import check_backs
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions.models import Suggestion
from app.domains.suggestions.service import dismiss_suggestion

TODAY = date(2026, 10, 20)  # Tuesday


async def _commitment(
    db,
    user_id: str,
    *,
    check_back_at: date = TODAY,
    what: str = "Run twice this week",
):
    """A promise whose check-back is due on ``check_back_at``."""
    return await commitments_service.create_commitment(
        db,
        user_id,
        what=what,
        due_at=check_back_at - timedelta(days=1),
        check_back_at=check_back_at,
        today=check_back_at - timedelta(days=1),
    )


async def _suggestions(db, user_id: str) -> list[Suggestion]:
    result = await db.execute(select(Suggestion).where(Suggestion.user_id == user_id))
    return list(result.scalars().all())


async def _events(db, user_id: str, event: str | None = None) -> list[CoachingDeliveryEvent]:
    stmt = select(CoachingDeliveryEvent).where(CoachingDeliveryEvent.user_id == user_id)
    if event is not None:
        stmt = stmt.where(CoachingDeliveryEvent.event == event)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def _state(db, user_id: str, commitment_id: str) -> CoachingSignalState:
    result = await db.execute(
        select(CoachingSignalState).where(
            CoachingSignalState.user_id == user_id,
            CoachingSignalState.kind == "commitment_due",
            CoachingSignalState.ref_id == commitment_id,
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
async def test_a_due_promise_is_staged_once_as_a_priority_bell_item(db, sample_user):
    commitment = await _commitment(db, sample_user.id)

    suggestion = await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY)

    assert suggestion is not None
    assert suggestion.type == coaching_suggestions.COACHING_CHECK_BACK
    assert suggestion.status == "pending"
    assert suggestion.body_text == "You said “Run twice this week”. How did it go?"
    parsed = suggestion.parsed_data
    assert parsed["commitment_id"] == commitment.id
    assert parsed["signal_kind"] == "commitment_due"
    # Instant tier + bell-only directive: a priority bell item, never a push.
    assert parsed["delivery"] == "priority_bell"
    # A check-back is stale the day after the promise's own check-back date.
    assert parsed["expires_at"] == TODAY.isoformat()
    assert parsed["check_back_at"] == TODAY.isoformat()

    sent = await _events(db, sample_user.id, "sent")
    assert [(row.kind, row.ref_type, row.ref_id) for row in sent] == [
        ("commitment_due", "commitment", commitment.id)
    ]
    state = await _state(db, sample_user.id, commitment.id)
    assert state.raised_count == 1
    assert state.last_raised_at is not None


@pytest.mark.asyncio
async def test_a_second_run_on_the_same_day_stages_nothing(db, sample_user):
    await _commitment(db, sample_user.id)

    first = await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY)
    second = await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY)

    assert first is not None
    assert second is None
    assert len(await _suggestions(db, sample_user.id)) == 1
    assert len(await _events(db, sample_user.id, "sent")) == 1
    commitment = (await _suggestions(db, sample_user.id))[0]
    assert (commitment.parsed_data or {}).get("commitment_id") == first.parsed_data["commitment_id"]


@pytest.mark.asyncio
async def test_only_due_promises_are_staged(db, sample_user):
    await _commitment(db, sample_user.id, check_back_at=TODAY + timedelta(days=3))

    assert await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY) is None
    assert await _suggestions(db, sample_user.id) == []
    assert await _events(db, sample_user.id) == []


@pytest.mark.asyncio
async def test_a_resolved_promise_is_never_staged(db, sample_user):
    commitment = await _commitment(db, sample_user.id)
    await commitments_service.resolve_commitment(
        db, sample_user.id, commitment.id, status=CommitmentStatus.kept
    )

    assert await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY) is None
    assert await _suggestions(db, sample_user.id) == []
    assert await _events(db, sample_user.id, "sent") == []


@pytest.mark.asyncio
async def test_the_oldest_due_promise_is_the_one_raised(db, sample_user):
    older = await _commitment(
        db, sample_user.id, check_back_at=TODAY - timedelta(days=2), what="Call the dentist"
    )
    await _commitment(db, sample_user.id, check_back_at=TODAY, what="Run twice this week")

    suggestion = await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY)

    assert suggestion is not None
    assert suggestion.parsed_data["commitment_id"] == older.id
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
    commitment = await _commitment(db, sample_user.id)

    assert await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY) is None
    assert await _events(db, sample_user.id, "sent") == []
    states = await db.execute(
        select(CoachingSignalState).where(
            CoachingSignalState.user_id == sample_user.id,
            CoachingSignalState.ref_id == commitment.id,
        )
    )
    assert states.scalars().all() == []


@pytest.mark.asyncio
async def test_staging_writes_no_notification_and_never_seeds_a_message(db, sample_user):
    await _commitment(db, sample_user.id)

    await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY)

    assert (await db.execute(select(Notification))).scalars().all() == []
    assert (await db.execute(select(Message))).scalars().all() == []
    assert (await db.execute(select(Conversation))).scalars().all() == []


@pytest.mark.asyncio
async def test_two_ignores_suppress_the_promise_and_stop_the_raises(db, sample_user):
    commitment = await _commitment(db, sample_user.id)

    first = await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY)
    assert first is not None
    await dismiss_suggestion(db, first)

    state = await _state(db, sample_user.id, commitment.id)
    assert state.last_outcome == "ignored"
    assert state.suppressed_until is None
    assert len(await _events(db, sample_user.id, "ignored")) == 1

    # The next local day: the cooldown has elapsed and the promise is still open.
    _rewind_raise(state)
    second = await check_backs.stage_due_check_backs(
        db, sample_user.id, today=TODAY + timedelta(days=1)
    )
    assert second is not None
    # One ignore demotes the instant tier; a check-back has no digest home, so
    # it waits as an ordinary bell item instead.
    assert second.parsed_data["delivery"] == "bell"

    await dismiss_suggestion(db, second)

    state = await _state(db, sample_user.id, commitment.id)
    assert state.last_outcome == "ignored"
    assert state.suppressed_until is not None
    assert len(await _events(db, sample_user.id, "ignored")) == 2

    # Two ignores silence the coach for 30 days: the promise stays open, but no
    # third bell item is raised.
    _rewind_raise(state)
    assert (
        await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY + timedelta(days=2))
        is None
    )
    assert len(await _suggestions(db, sample_user.id)) == 2
    assert commitment.status == "open"


@pytest.mark.asyncio
async def test_dismissing_a_resolved_promise_is_not_an_ignore(db, sample_user):
    commitment = await _commitment(db, sample_user.id)
    suggestion = await check_backs.stage_due_check_backs(db, sample_user.id, today=TODAY)
    assert suggestion is not None

    await commitments_service.resolve_commitment(
        db, sample_user.id, commitment.id, status=CommitmentStatus.kept
    )
    await dismiss_suggestion(db, suggestion)

    assert await _events(db, sample_user.id, "ignored") == []
    state = await _state(db, sample_user.id, commitment.id)
    assert state.last_outcome == "kept"


@pytest.mark.asyncio
async def test_resolving_instruments_answered_and_changed(db, sample_user):
    commitment = await _commitment(db, sample_user.id)

    await commitments_service.resolve_commitment(
        db,
        sample_user.id,
        commitment.id,
        status=CommitmentStatus.moved,
        reason=CommitmentReason.capacity,
    )

    events = await _events(db, sample_user.id)
    assert len(events) == 2
    assert {row.event for row in events} == {"answered", "changed"}
    assert {row.ref_id for row in events} == {commitment.id}
    state = await _state(db, sample_user.id, commitment.id)
    assert state.last_outcome == "moved"


@pytest.mark.asyncio
async def test_a_kept_answer_is_answered_but_not_changed(db, sample_user):
    commitment = await _commitment(db, sample_user.id)

    await commitments_service.resolve_commitment(
        db, sample_user.id, commitment.id, status=CommitmentStatus.kept
    )

    assert [row.event for row in await _events(db, sample_user.id)] == ["answered"]
    state = await _state(db, sample_user.id, commitment.id)
    assert state.last_outcome == "kept"


@pytest.mark.asyncio
async def test_staging_for_all_users_counts_only_new_raises(db, sample_user, other_user):
    await _commitment(db, sample_user.id, what="Run twice this week")
    await _commitment(db, other_user.id, what="Call the dentist")
    await _commitment(db, sample_user.id, check_back_at=TODAY + timedelta(days=4), what="Later")

    assert await check_backs.stage_due_check_backs_for_all_users(db, today=TODAY) == 2
    assert await check_backs.stage_due_check_backs_for_all_users(db, today=TODAY) == 0
    assert len(await _suggestions(db, sample_user.id)) == 1
    assert len(await _suggestions(db, other_user.id)) == 1


@pytest.mark.asyncio
async def test_delivery_event_helper_validates_and_declares_the_effect(db, sample_user):
    from app.core.effects import current_effects, drain_effects

    drain_effects()
    row = await record_delivery_event(
        db, sample_user.id, kind="commitment_due", event="sent", ref_id="commitment-1"
    )
    assert row.event == "sent"
    assert "coaching" in current_effects()
    assert "sent" in DELIVERY_EVENTS

    with pytest.raises(ValueError, match="Unknown coaching delivery event"):
        await record_delivery_event(db, sample_user.id, kind="commitment_due", event="pushed")


def test_check_back_surface_keeps_an_ignored_item_in_the_bell():
    from app.domains.coaching.delivery import compute_delivery
    from app.domains.coaching.signals import (
        COOLDOWN_DUE_COMMITMENT,
        PRIORITY_DUE_COMMITMENT,
        Signal,
    )

    signal = Signal(
        kind="commitment_due",
        priority=PRIORITY_DUE_COMMITMENT,
        severity="info",
        sample_size=1,
        minimum=1,
        statement="Run twice",
        question="How did it go?",
        cooldown=COOLDOWN_DUE_COMMITMENT,
    )
    ignored = CoachingSignalState(
        user_id="u",
        kind="commitment_due",
        ref_type="commitment",
        ref_id="c",
        last_outcome="ignored",
        last_raised_at=datetime(2026, 10, 19, 9, 0),
    )

    assert check_backs.check_back_surface(compute_delivery(signal)) == "priority_bell"
    assert check_backs.check_back_surface(compute_delivery(signal, ignored)) == "bell"
