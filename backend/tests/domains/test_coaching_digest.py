"""Daily digest assembly (#186).

The tests pin the behaviour the evening surface depends on: a hard cap, only
digest-tier signals, idempotence within a day, carry-over exactly once, and the
answer path feeding the reason taxonomy back into the signal framework. No
notification is written anywhere here — the digest lives inside the daily
summary.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from app.core.effects import current_effects, drain_effects
from app.core.models import User
from app.domains.coaching.digest import (
    DIGEST_ANSWER_STATUSES,
    DIGEST_CAP,
    DigestItemNotFoundError,
    answer_digest_item,
    build_digest,
    pending_digest,
)
from app.domains.coaching.digest_models import CoachingDigestItem
from app.domains.coaching.models import CoachingSignalState
from app.domains.coaching.reads import SignalRead
from app.domains.coaching.reasons import REASONS
from app.domains.coaching.service import record_signal_outcome
from app.domains.coaching.signals import (
    COOLDOWN_DUE_TASK,
    COOLDOWN_PATTERN,
    PRIORITY_DUE_TASK,
    PRIORITY_PATTERN,
    Signal,
)
from app.domains.notifications.models import Notification

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 10, 20, 16, 0, tzinfo=UTC)
DAY = date(2026, 10, 20)


def _signal(kind: str, **overrides) -> Signal:
    base = dict(
        kind=kind,
        priority=PRIORITY_PATTERN,
        severity="info",
        sample_size=3,
        minimum=3,
        statement=f"{kind} statement",
        question=f"{kind} question?",
        cooldown=COOLDOWN_PATTERN,
    )
    base.update(overrides)
    return Signal(**base)


def _read(*signals: Signal) -> SignalRead:
    async def read(_ctx) -> list[Signal]:
        return list(signals)

    return read


def _instant_signal() -> Signal:
    return _signal(
        "task_overdue",
        priority=PRIORITY_DUE_TASK,
        cooldown=COOLDOWN_DUE_TASK,
    )


async def _items(db, user_id: str, day: date) -> list[CoachingDigestItem]:
    result = await db.execute(
        select(CoachingDigestItem)
        .where(CoachingDigestItem.user_id == user_id, CoachingDigestItem.day == day)
        .order_by(CoachingDigestItem.id)
    )
    return list(result.scalars().all())


async def _state(db, user_id: str, kind: str) -> CoachingSignalState | None:
    return await db.scalar(
        select(CoachingSignalState).where(
            CoachingSignalState.user_id == user_id,
            CoachingSignalState.kind == kind,
        )
    )


async def test_digest_is_capped_at_three_and_excludes_instant_signals(db, sample_user):
    digest_signals = [_signal(f"pattern_{index}") for index in range(5)]

    items = await build_digest(
        db,
        sample_user.id,
        today=DAY,
        reads=(_read(*digest_signals, _instant_signal()),),
        now=NOW,
    )

    assert len(items) == DIGEST_CAP
    assert len(await _items(db, sample_user.id, DAY)) == DIGEST_CAP
    assert all(item.kind != "task_overdue" for item in items)
    assert all(item.status == "pending" for item in items)
    assert all(item.carried_from is None for item in items)


async def test_a_signal_demoted_to_quiet_is_not_in_the_digest(db, sample_user):
    demoted = _signal("demoted_pattern")
    done = _signal("done_pattern")
    await record_signal_outcome(db, sample_user.id, demoted, "ignored", now=NOW)

    items = await build_digest(
        db,
        sample_user.id,
        today=DAY,
        reads=(_read(demoted, done),),
        now=NOW,
    )

    assert [item.kind for item in items] == ["done_pattern"]


async def test_same_day_build_is_idempotent_and_does_not_reraise(db, sample_user):
    signals = [_signal("alpha"), _signal("beta")]
    read = _read(*signals)

    first = await build_digest(db, sample_user.id, today=DAY, reads=(read,), now=NOW)
    second = await build_digest(db, sample_user.id, today=DAY, reads=(read,), now=NOW)
    third = await pending_digest(db, sample_user.id, today=DAY, reads=(read,), now=NOW)

    assert [item.id for item in first] == [item.id for item in second]
    assert [item.id for item in first] == [item.id for item in third]
    assert len(await _items(db, sample_user.id, DAY)) == 2

    alpha_state = await _state(db, sample_user.id, "alpha")
    assert alpha_state is not None and alpha_state.raised_count == 1


async def test_unanswered_item_carries_over_once_then_expires(db, sample_user):
    read = _read(_signal("carry_me"))

    day_one = await build_digest(db, sample_user.id, today=DAY, reads=(read,), now=NOW)
    day_two = await build_digest(
        db,
        sample_user.id,
        today=DAY + timedelta(days=1),
        reads=(read,),
        now=NOW + timedelta(days=1),
    )
    day_three = await build_digest(
        db,
        sample_user.id,
        today=DAY + timedelta(days=2),
        reads=(read,),
        now=NOW + timedelta(days=2),
    )

    assert len(day_one) == 1
    assert len(day_two) == 1
    assert day_two[0].carried_from == DAY
    assert day_two[0].kind == "carry_me"
    assert day_three == []

    yesterday_item = (await _items(db, sample_user.id, DAY))[0]
    carried_item = (await _items(db, sample_user.id, DAY + timedelta(days=1)))[0]
    assert yesterday_item.status == "expired"
    assert carried_item.status == "expired"


async def test_carried_items_consume_the_cap_before_fresh_signals(db, sample_user):
    first_day = await build_digest(
        db,
        sample_user.id,
        today=DAY,
        reads=(_read(_signal("one"), _signal("two"), _signal("three"), _signal("four")),),
        now=NOW,
    )
    assert len(first_day) == DIGEST_CAP

    second_day = await build_digest(
        db,
        sample_user.id,
        today=DAY + timedelta(days=1),
        reads=(_read(_signal("fresh")),),
        now=NOW + timedelta(days=1),
    )

    assert len(second_day) == DIGEST_CAP
    assert all(item.carried_from == DAY for item in second_day)
    assert all(item.status == "pending" for item in second_day)


@pytest.mark.parametrize("reason", REASONS)
async def test_each_reason_resolves_an_item_and_teaches_the_framework(db, sample_user, reason):
    index = REASONS.index(reason)
    status = DIGEST_ANSWER_STATUSES[index % len(DIGEST_ANSWER_STATUSES)]
    expected_outcome = {"done": "done", "moved": "moved", "dropped": "dropped"}[status]

    items = await build_digest(
        db,
        sample_user.id,
        today=DAY,
        reads=(_read(_signal("answer_me")),),
        now=NOW,
    )
    item = items[0]

    answered = await answer_digest_item(
        db, sample_user.id, item.id, status=status, reason=reason, now=NOW
    )

    assert answered.status == "answered"
    assert answered.answer_reason == reason
    state = await _state(db, sample_user.id, "answer_me")
    assert state is not None
    assert state.last_outcome == expected_outcome


async def test_bad_status_or_reason_is_rejected(db, sample_user):
    items = await build_digest(
        db,
        sample_user.id,
        today=DAY,
        reads=(_read(_signal("answer_me")),),
        now=NOW,
    )
    item = items[0]

    with pytest.raises(ValueError, match="Unknown digest answer status"):
        await answer_digest_item(db, sample_user.id, item.id, status="nope", reason=REASONS[0])
    with pytest.raises(ValueError, match="Unknown coaching reason"):
        await answer_digest_item(db, sample_user.id, item.id, status="done", reason="nope")

    assert (await _items(db, sample_user.id, DAY))[0].status == "pending"


async def test_another_users_item_is_not_found(db, sample_user):
    other = User(email="other@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    items = await build_digest(
        db,
        sample_user.id,
        today=DAY,
        reads=(_read(_signal("answer_me")),),
        now=NOW,
    )

    with pytest.raises(DigestItemNotFoundError):
        await answer_digest_item(
            db, other.id, items[0].id, status="done", reason=REASONS[0], now=NOW
        )
    assert (await _items(db, sample_user.id, DAY))[0].status == "pending"


async def test_digest_writes_declare_coaching_and_create_no_notification(db, sample_user):
    drain_effects()

    items = await build_digest(
        db,
        sample_user.id,
        today=DAY,
        reads=(_read(_signal("answer_me")),),
        now=NOW,
    )
    assert "coaching" in current_effects()

    await answer_digest_item(
        db, sample_user.id, items[0].id, status="dropped", reason="no-longer-matters", now=NOW
    )
    assert "coaching" in current_effects()

    notifications = await db.scalar(select(func.count()).select_from(Notification))
    assert notifications == 0


# --- Journal prompts and carry-over (#549) -----------------------------------


def _journal_prompt(user_id: str, day: date, question: str, **overrides) -> CoachingDigestItem:
    base = dict(
        user_id=user_id,
        day=day,
        kind="journal_question",
        ref_type="journal",
        ref_id=str(abs(hash(question)))[:12],
        statement="",
        question=question,
        status="pending",
        source="journal",
    )
    base.update(overrides)
    return CoachingDigestItem(**base)


async def test_prompts_are_three_coach_then_journal_and_never_used_ones(db, sample_user):
    from app.domains.coaching.digest import journal_prompts

    db.add(_journal_prompt(sample_user.id, DAY, "What made the run feel easy?"))
    db.add(_journal_prompt(sample_user.id, DAY, "Already used?", status="accepted"))
    await db.flush()
    read = _read(*[_signal(f"pattern_{index}") for index in range(5)])

    prompts = await journal_prompts(db, sample_user.id, today=DAY, reads=(read,), now=NOW)

    assert [p.source for p in prompts] == ["coach", "coach", "coach", "journal"]
    assert all(p.status == "pending" for p in prompts)


async def test_unanswered_prompt_of_either_source_is_offered_once_next_day(db, sample_user):
    from app.domains.coaching.digest import journal_prompts

    next_day = DAY + timedelta(days=1)
    await build_digest(db, sample_user.id, today=DAY, reads=(_read(_signal("alpha")),), now=NOW)
    db.add(_journal_prompt(sample_user.id, DAY, "What made the run feel easy?"))
    await db.flush()

    day_two = await journal_prompts(
        db, sample_user.id, today=next_day, reads=(_read(),), now=NOW + timedelta(days=1)
    )
    assert {(p.kind, p.source, p.carried_from) for p in day_two} == {
        ("alpha", "coach", DAY),
        ("journal_question", "journal", DAY),
    }

    day_three = await journal_prompts(
        db,
        sample_user.id,
        today=next_day + timedelta(days=1),
        reads=(_read(),),
        now=NOW + timedelta(days=2),
    )
    assert day_three == []


async def test_journal_prompt_added_before_the_day_is_built_does_not_block_the_coach(
    db, sample_user
):
    from app.domains.coaching.digest import journal_prompts

    db.add(_journal_prompt(sample_user.id, DAY, "What made the run feel easy?"))
    await db.flush()

    prompts = await journal_prompts(
        db, sample_user.id, today=DAY, reads=(_read(_signal("alpha")),), now=NOW
    )

    assert [p.source for p in prompts] == ["coach", "journal"]


async def test_stale_task_prompt_names_the_task_by_title(db, sample_user):
    from app.domains.coaching.context import coach_context
    from app.domains.coaching.task_stale import task_stale_read
    from app.domains.tasks.models import Task

    db.add(
        Task(
            user_id=sample_user.id,
            title="Renew passport",
            scheduled_date=DAY - timedelta(days=55),
        )
    )
    await db.flush()

    signals = await task_stale_read(await coach_context(db, sample_user.id, today=DAY))

    assert [s.question for s in signals] == ["“Renew passport” has waited 55 days. Still want it?"]
