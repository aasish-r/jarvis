"""The daily digest (#186): tier-2 delivery for every non-instant observation.

Ruling 20 gives the coach three places to wait. The digest is the default one:
at journal time the user is already reflective, so the coach states what it
noticed and asks what is worth acting on. This module owns assembly, the cap,
the one-time carry-over and the answer path; the daily reflection domain owns
persistence of the summary itself.

Design decisions enforced here:

- **Digest tier only.** A signal reaches the digest when
  ``delivery.compute_delivery(...).tier`` is ``DIGEST``. An instant signal
  (``task_overdue`` and friends) belongs in the priority bell and never appears
  here; a quiet signal was demoted by silence and waits in the bell.
- **Cap.** At most ``DIGEST_CAP`` items per user-local day. Carried items take
  priority over fresh ones, so a busy carry-over day never exceeds the cap.
- **Carry over once.** An unanswered item is copied to the next day with
  ``carried_from`` set. An item that already carries is never copied again: it
  expires with the day it was shown.
- **Prompts (#549).** The same rows are the journal page's prompts:
  ``journal_prompts`` lists up to ``DIGEST_CAP`` coach prompts then the journal
  reader's, never an accepted, answered, retired or expired one; ``accept_prompt``
  marks one accepted and returns its "Jarvis asked" line. A prompt of either
  source still pending at day's end is carried once, with its source, unless
  today already holds the same key (then it just expires).
- **Idempotence.** Building a day twice returns the same rows and creates no
  duplicates; the unique ``(user, day, kind, ref_type, ref_id)`` key is the last
  line of defence.

No notification rows are written: the digest is a surface inside the daily
summary, not a push.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.coaching import digest_models  # noqa: F401 - registers the table
from app.domains.coaching.context import CoachContext, coach_context
from app.domains.coaching.delivery import DeliveryTier, compute_delivery
from app.domains.coaching.digest_models import (
    DIGEST_SOURCE_COACH,
    DIGEST_SOURCE_JOURNAL,
    DIGEST_STATUS_ACCEPTED,
    DIGEST_STATUS_ANSWERED,
    DIGEST_STATUS_EXPIRED,
    DIGEST_STATUS_PENDING,
    CoachingDigestItem,
)
from app.domains.coaching.reads import SIGNAL_READS, SignalRead
from app.domains.coaching.reasons import REASONS
from app.domains.coaching.service import (
    _collect_candidates,
    _is_eligible,
    _load_states,
    _resolve_now,
    _state_key,
    record_signal_outcome,
    record_signal_raised,
)
from app.domains.coaching.signals import PRIORITY_PATTERN, Signal
from app.domains.coaching.task_stale import TASK_STALE_SIGNAL_KIND

#: The user definitely sees at most this many observations in one evening.
DIGEST_CAP = 3

#: Statuses stored on an item. The answer's outcome is not a stored status: it
#: resolves the item (``answered``) and is recorded on the signal framework.
DIGEST_STATUSES: tuple[str, ...] = ("pending", "answered", "expired", "accepted", "retired")

#: One-tap outcomes accepted by the answer endpoint (ADR-0035: no ``moved``).
DIGEST_ANSWER_STATUSES: tuple[str, ...] = ("done", "dropped")

# The framework outcome each answer feeds back.
_OUTCOME_FOR_ANSWER: dict[str, str] = {
    "done": "done",
    "dropped": "dropped",
}


class DigestItemNotFoundError(LookupError):
    """Raised when the item is missing or belongs to another user."""


def _item_key(item: CoachingDigestItem) -> tuple[str, str, str]:
    return (item.kind, item.ref_type, item.ref_id)


async def _items_for_day(db: AsyncSession, user_id: str, day: date) -> list[CoachingDigestItem]:
    result = await db.execute(
        select(CoachingDigestItem)
        .where(CoachingDigestItem.user_id == user_id, CoachingDigestItem.day == day)
        .order_by(CoachingDigestItem.created_at.asc(), CoachingDigestItem.id.asc())
    )
    return list(result.scalars().all())


async def _expire_previous_day(
    db: AsyncSession, user_id: str, day: date, today_keys: set[tuple[str, str, str]]
) -> list[CoachingDigestItem]:
    """Carry yesterday's pending items at most once, then close yesterday.

    The query happens before the expiry write on purpose: the same rows are
    both candidates to carry and items that must stop being pending. A carried
    row is ``expired`` on its original day — it was not answered — and a fresh
    ``pending`` copy is created for today. An item whose key today already
    holds (the journal reader asked the same question this morning) is expired
    without a copy: the unique day key allows one row, and today's already asks.
    """
    yesterday = day - timedelta(days=1)
    result = await db.execute(
        select(CoachingDigestItem)
        .where(
            CoachingDigestItem.user_id == user_id,
            CoachingDigestItem.day == yesterday,
            CoachingDigestItem.status == "pending",
        )
        .order_by(CoachingDigestItem.created_at.asc(), CoachingDigestItem.id.asc())
    )
    pending = list(result.scalars().all())
    if not pending:
        return []

    carried: list[CoachingDigestItem] = []
    for item in pending:
        item.status = "expired"
        if item.carried_from is not None or len(carried) >= DIGEST_CAP:
            continue
        if _item_key(item) in today_keys:
            continue
        carried.append(
            CoachingDigestItem(
                user_id=user_id,
                day=day,
                kind=item.kind,
                ref_type=item.ref_type,
                ref_id=item.ref_id,
                statement=item.statement,
                question=item.question,
                status="pending",
                carried_from=yesterday,
                answer_reason=None,
                source=item.source,
            )
        )
        db.add(carried[-1])
    await db.flush()
    write_effect(EffectResource.coaching)
    return carried


async def _digest_signals(
    ctx: CoachContext, *, reads: Sequence[SignalRead] | None = None, now: datetime
) -> list[Signal]:
    """Every eligible signal whose computed delivery tier is the digest.

    Same candidates and same eligibility rules as ``select_signal`` — this only
    changes the final cut from "best one" to "all digest-tier ones", because the
    digest exists to batch them.
    """
    resolved_reads = SIGNAL_READS if reads is None else reads
    candidates = await _collect_candidates(ctx, resolved_reads)
    if not candidates:
        return []

    states = await _load_states(ctx.db, ctx.user_id)
    digest: list[Signal] = []
    for signal in candidates:
        state = states.get(_state_key(signal))
        if not _is_eligible(signal, state, now):
            continue
        if compute_delivery(signal, state).tier is not DeliveryTier.DIGEST:
            continue
        digest.append(signal)
    return digest


async def build_digest(
    db: AsyncSession,
    user_id: str,
    *,
    today: date | None = None,
    reads: Sequence[SignalRead] | None = None,
    now: datetime | None = None,
) -> list[CoachingDigestItem]:
    """Assemble (or return) one user-local day's digest.

    Idempotent: an existing day is returned unchanged. On first assembly the
    previous day is closed (carry-over at most once, the rest expired), then up
    to the remaining cap is filled from fresh digest-tier signals. Persisting a
    fresh item stamps its raise through ``record_signal_raised`` so the signal's
    own cooldown applies tomorrow; a carried copy is not re-raised.
    """
    ctx = await coach_context(db, user_id, today=today)
    day = ctx.today

    existing = await _items_for_day(db, user_id, day)
    # The journal reader may add rows before the day is assembled, so only a
    # coach or carried row proves the day was built.
    if any(i.source == DIGEST_SOURCE_COACH or i.carried_from is not None for i in existing):
        return existing

    now_utc = await _resolve_now(db, user_id, now)

    carried = await _expire_previous_day(db, user_id, day, {_item_key(item) for item in existing})
    items = list(carried)
    remaining = DIGEST_CAP - sum(1 for item in items if item.source == DIGEST_SOURCE_COACH)
    seen = {_item_key(item) for item in existing} | {_item_key(item) for item in items}

    if remaining > 0:
        for signal in await _digest_signals(ctx, reads=reads, now=now_utc):
            key = (signal.kind, signal.ref_type or "", signal.ref_id or "")
            if key in seen:
                continue
            item = CoachingDigestItem(
                user_id=user_id,
                day=day,
                kind=signal.kind,
                ref_type=signal.ref_type or "",
                ref_id=signal.ref_id or "",
                statement=signal.statement,
                question=signal.question,
                status="pending",
                carried_from=None,
                answer_reason=None,
            )
            db.add(item)
            items.append(item)
            seen.add(key)
            await record_signal_raised(db, user_id, signal, now=now_utc)
            remaining -= 1
            if remaining == 0:
                break

    if items:
        await db.flush()
        write_effect(EffectResource.coaching)
        # Re-read so a second call and the first agree on ordering.
        return await _items_for_day(db, user_id, day)

    # Nothing carried or fresh: the day is whatever the journal reader added.
    return existing


async def pending_digest(
    db: AsyncSession,
    user_id: str,
    *,
    today: date | None = None,
    reads: Sequence[SignalRead] | None = None,
    now: datetime | None = None,
) -> list[CoachingDigestItem]:
    """The day's digest, building it only when the day has no rows yet."""
    ctx = await coach_context(db, user_id, today=today)
    existing = await _items_for_day(db, user_id, ctx.today)
    if any(i.source == DIGEST_SOURCE_COACH or i.carried_from is not None for i in existing):
        return existing
    return await build_digest(db, user_id, today=ctx.today, reads=reads, now=now)


async def get_digest_item(
    db: AsyncSession, user_id: str, item_id: str
) -> CoachingDigestItem | None:
    """Owner-scoped item lookup; another user's id is indistinguishable from absent."""
    return await db.scalar(
        select(CoachingDigestItem).where(
            CoachingDigestItem.user_id == user_id,
            CoachingDigestItem.id == item_id,
        )
    )


def _signal_for_item(item: CoachingDigestItem) -> Signal:
    """Reconstruct the framework identity of a stored item for an outcome write."""
    return Signal(
        kind=item.kind,
        priority=PRIORITY_PATTERN,
        severity="info",
        sample_size=1,
        minimum=1,
        statement=item.statement,
        question=item.question,
        cooldown=timedelta(0),
        ref_type=item.ref_type or None,
        ref_id=item.ref_id or None,
    )


async def answer_digest_item(
    db: AsyncSession,
    user_id: str,
    item_id: str,
    *,
    status: str,
    reason: str | None,
    now: datetime | None = None,
) -> CoachingDigestItem:
    """Resolve one item in one tap and teach the framework what happened.

    ``status`` is the outcome (``done | dropped``); the stored item becomes
    ``answered``. The reason is optional for both outcomes; when given it must be
    one of the closed eight, because the reason is what selects the next move.
    """
    if status not in DIGEST_ANSWER_STATUSES:
        raise ValueError(f"Unknown digest answer status: {status!r}")
    if reason is not None and reason not in REASONS:
        raise ValueError(f"Unknown coaching reason: {reason!r}")

    item = await get_digest_item(db, user_id, item_id)
    if item is None:
        raise DigestItemNotFoundError(item_id)
    if item.status != "pending":
        raise ValueError("That digest item is already resolved or expired.")

    item.status = "answered"
    item.answer_reason = reason
    await db.flush()
    await record_signal_outcome(
        db, user_id, _signal_for_item(item), _OUTCOME_FOR_ANSWER[status], now=now
    )
    write_effect(EffectResource.coaching)
    return item


def prompt_question(item: CoachingDigestItem) -> str:
    """The standalone question the journal page shows for one open prompt.

    A journal prompt and a task-stale prompt already carry their subject in
    ``question``; every other coach signal states its subject in ``statement``
    (the sleep window, the miss count) and asks a short follow-up, so the two
    read as one sentence.
    """
    if item.source == DIGEST_SOURCE_JOURNAL or item.kind == TASK_STALE_SIGNAL_KIND:
        return item.question
    statement = item.statement.strip()
    return f"{statement} {item.question}".strip() if statement else item.question


async def journal_prompts(
    db: AsyncSession,
    user_id: str,
    *,
    today: date | None = None,
    reads: Sequence[SignalRead] | None = None,
    now: datetime | None = None,
) -> list[CoachingDigestItem]:
    """The day's open prompts: up to ``DIGEST_CAP`` coach ones, then journal ones."""
    items = await pending_digest(db, user_id, today=today, reads=reads, now=now)
    pending = [item for item in items if item.status == DIGEST_STATUS_PENDING]
    coach = [item for item in pending if item.source == DIGEST_SOURCE_COACH][:DIGEST_CAP]
    journal = [item for item in pending if item.source != DIGEST_SOURCE_COACH]
    return coach + journal


async def accept_prompt(db: AsyncSession, user_id: str, item_id: str) -> CoachingDigestItem:
    """Mark one open prompt accepted; the AI layer words its "Jarvis asked" line.

    Formatting lives in ``app/ai/coaching_digest.py`` because the journal domain's
    ``asked_lines`` helper must not become a coaching import (domain cycle).
    """
    item = await get_digest_item(db, user_id, item_id)
    if item is None:
        raise DigestItemNotFoundError(item_id)
    if item.status != DIGEST_STATUS_PENDING:
        raise ValueError("That prompt is already used.")
    item.status = DIGEST_STATUS_ACCEPTED
    await db.flush()
    write_effect(EffectResource.coaching)
    return item


def digest_item_payload(item: CoachingDigestItem) -> dict:
    """The JSON shape the daily-summary prompt and the API share."""
    return {
        "id": item.id,
        "kind": item.kind,
        "statement": item.statement,
        "question": item.question,
        "status": item.status,
        "carried_from": item.carried_from.isoformat() if item.carried_from else None,
        "answer_reason": item.answer_reason,
    }


#: The statuses the coach digest shows (#186). ``accepted`` and ``retired`` are
#: journal-page states (#549) the phone and the daily reflection never see.
COACH_DIGEST_STATUSES = frozenset(
    {DIGEST_STATUS_PENDING, DIGEST_STATUS_ANSWERED, DIGEST_STATUS_EXPIRED}
)


def coach_digest(items: list[CoachingDigestItem]) -> list[CoachingDigestItem]:
    """The digest as the reads return it: coach-source rows in the known statuses.

    ``GET /api/coaching/digest``, the device ``/device/today`` digest and the
    daily reflection's ``digest_items`` all use this one list. Journal-source
    prompts and tapped (``accepted``) or answered-in-writing (``retired``) rows
    belong to the journal page: a tapped prompt already sits in the entry as a
    "Jarvis asked" line, which the reflection prompt reads as Jarvis's question.
    """
    return [
        item
        for item in items
        if item.source == DIGEST_SOURCE_COACH and item.status in COACH_DIGEST_STATUSES
    ]


__all__ = [
    "COACH_DIGEST_STATUSES",
    "DIGEST_ANSWER_STATUSES",
    "DIGEST_CAP",
    "DIGEST_STATUSES",
    "DigestItemNotFoundError",
    "accept_prompt",
    "answer_digest_item",
    "build_digest",
    "coach_digest",
    "digest_item_payload",
    "get_digest_item",
    "journal_prompts",
    "pending_digest",
    "prompt_question",
]
