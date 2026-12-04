"""Coaching bell items: check-backs and offers (#179).

Ruling 20 and HANDOFF §10 blocker 3: the coach's non-urgent agenda is a
``Suggestion`` — never a notification kind, never a second inbox, never a push.
Two types share this module:

- ``coaching_check_back`` — a coach check asking what happened. Opening it seeds
  the conversation; answering it records the outcome. The row itself is created
  by the delivery slice (#183); this module owns its shape, copy, ordering and
  expiry, plus the seeded-message seam.
- ``coaching_offer`` — a signal-driven plan change offered as a conversation.

Everything here is stored in the existing ``Suggestion`` row: the coaching
fields live in ``parsed_data``, so this slice needs no migration. Reads stay
honest — an expired coaching item is hidden rather than shown stale — and no
code path creates a ``Notification`` or writes signal state (#183).
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import today as user_today
from app.domains.coaching.signals import TASK_OVERDUE_SIGNAL_KIND
from app.domains.suggestions import card_name, finance_renewal, finance_review, statement_unlock
from app.domains.suggestions.models import Suggestion
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)

COACHING_CHECK_BACK = "coaching_check_back"
COACHING_OFFER = "coaching_offer"

COACHING_TYPES: tuple[str, ...] = (COACHING_CHECK_BACK, COACHING_OFFER)

# Bell order (lowest first). Everything non-coaching keeps today's newest-first
# order after the coaching ranks.
CHECK_BACK_RANK = 0
OFFER_RANK = 1
DEFAULT_RANK = 2

_RANKS = {
    COACHING_CHECK_BACK: CHECK_BACK_RANK,
    COACHING_OFFER: OFFER_RANK,
}

# The signal kind a check-back is the bell form of (#177's instant allowlist).
CHECK_BACK_SIGNAL_KIND = TASK_OVERDUE_SIGNAL_KIND
DEFAULT_OFFER_SIGNAL_KIND = "plan_offer"

# A check-back may be answered with either terminal outcome; moving is a plan edit.
ALLOWED_OUTCOMES: tuple[str, ...] = ("done", "dropped")

# Task statuses that are no longer waiting for the coach's question.
CHECK_BACK_EXCLUDED_TASK_STATUSES: tuple[str, ...] = ("done", "skipped")

# The bell form of a check-back: a priority item on its first raise, an ordinary
# bell item once the signal was ignored (the digest never carries one, #183).
CHECK_BACK_DELIVERIES: tuple[str, ...] = ("priority_bell", "bell")

# Expiry is a user-local date, inclusive: the item is stale the next day.
OFFER_TTL_DAYS = 7

# The coach speaks rarely: at most this many pending coaching items at once.
# No queue and no eviction — a creator simply returns None past the cap.
MAX_PENDING_COACHING = 5


def is_coaching(suggestion_type: str | None) -> bool:
    return suggestion_type in COACHING_TYPES


#: Bell items that are opened into a Conversation and answered there, never
#: approved: a check-back, a Money question (``finance_review``), a renewal
#: prompt (``finance_renewal``) and a locked statement's unlock need
#: (``statement_unlock``) and a card's name question (``card_name``), both
#: answered in the bell itself, never in a chat.
OPENED_NOT_APPROVED_TYPES: tuple[str, ...] = (
    COACHING_CHECK_BACK,
    finance_review.FINANCE_REVIEW,
    finance_renewal.FINANCE_RENEWAL,
    statement_unlock.STATEMENT_UNLOCK,
    card_name.CARD_NAME,
)


def is_opened_not_approved(suggestion_type: str | None) -> bool:
    return suggestion_type in OPENED_NOT_APPROVED_TYPES


def bell_rank(suggestion_type: str | None) -> int:
    """The bell rank for a suggestion type; non-coaching sorts after coaching."""
    if suggestion_type is None:
        return DEFAULT_RANK
    return _RANKS.get(suggestion_type, DEFAULT_RANK)


def suggestion_bell_rank(suggestion: Suggestion) -> int:
    """The bell rank of one item; Money questions rank by their kind.

    Money items (``finance_review``) sort after everything else, account
    questions before row questions, so the coaching agenda keeps the top of
    the bell and a Money backlog sits together at its foot.
    """
    if finance_review.is_finance_review(suggestion.type):
        return finance_review.bell_rank(suggestion.parsed_data)
    if finance_renewal.is_finance_renewal(suggestion.type):
        return finance_renewal.RENEWAL_RANK
    if statement_unlock.is_statement_unlock(suggestion.type):
        return statement_unlock.STATEMENT_UNLOCK_RANK
    if card_name.is_card_name(suggestion.type):
        return card_name.CARD_NAME_RANK
    return bell_rank(suggestion.type)


def sort_bell_order(suggestions: list[Suggestion]) -> list[Suggestion]:
    """Canonical bell order: rank first, then newest within a rank.

    Two stable sorts instead of a composite key so rows without a comparable
    ``created_at`` (unflushed in tests) still land deterministically.
    """
    newest_first = sorted(
        suggestions,
        key=lambda suggestion: suggestion.created_at or datetime.min,
        reverse=True,
    )
    return sorted(newest_first, key=suggestion_bell_rank)


def parse_date(value: Any) -> date | None:
    """Parse an ISO date string from ``parsed_data``; tolerant on purpose."""
    if value is None or value == "":
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def expires_on(parsed_data: dict[str, Any] | None) -> date | None:
    return parse_date((parsed_data or {}).get("expires_at"))


def is_expired(suggestion: Suggestion, on: date) -> bool:
    """A coaching item is stale the day after its expiry date."""
    if not is_coaching(suggestion.type):
        return False
    expiry = expires_on(suggestion.parsed_data)
    return expiry is not None and on > expiry


def check_back_body(what: str) -> str:
    """Deterministic check-back copy: quotes the task, asks rather than asserts."""
    return f"You said “{what.strip()}”. How did it go?"


async def _pending_coaching(db: AsyncSession, user_id: str) -> list[Suggestion]:
    result = await db.execute(
        select(Suggestion).where(
            Suggestion.user_id == user_id,
            Suggestion.status == "pending",
            Suggestion.type.in_(COACHING_TYPES),
        )
    )
    return list(result.scalars().all())


async def _has_capacity(db: AsyncSession, user_id: str, on: date) -> bool:
    pending = [s for s in await _pending_coaching(db, user_id) if not is_expired(s, on)]
    return len(pending) < MAX_PENDING_COACHING


def _stamp_expired(suggestion: Suggestion, on: date) -> None:
    """Mark a stale pending row dismissed in a creation path (never on a read)."""
    if suggestion.status == "pending" and is_expired(suggestion, on):
        suggestion.status = "dismissed"
        suggestion.resolved_at = datetime.now()


def _add(db: AsyncSession, suggestion: Suggestion) -> None:
    db.add(suggestion)
    write_effect(EffectResource.suggestions)


async def create_coaching_check_back(
    db: AsyncSession,
    user_id: str,
    task: Task,
    *,
    today: date | None = None,
    delivery: str = "priority_bell",
) -> Suggestion | None:
    """Raise (or refresh) the check-back for one open, overdue task.

    The delivery slice (#183) calls this the day after the task was due. At most
    one pending check-back exists per task; a second call for the same task-day
    is idempotent, and a stale pending row is hidden and replaced rather than
    duplicated. ``delivery`` is the computed bell form — priority on the first
    raise, ordinary after an ignore — never a push.
    """
    if task.user_id != user_id:
        raise ValueError("Task belongs to another user.")
    if task.deleted_at is not None:
        raise ValueError("A deleted task cannot raise a check-back.")
    if task.status in CHECK_BACK_EXCLUDED_TASK_STATUSES:
        raise ValueError("Only an open task can raise a check-back.")
    if task.due_date is None:
        raise ValueError("A check-back needs a task that was due.")
    if delivery not in CHECK_BACK_DELIVERIES:
        raise ValueError(f"Unknown check-back delivery: {delivery!r}")
    on = today if today is not None else await user_today(db, user_id)

    existing = next(
        (
            suggestion
            for suggestion in await _pending_coaching(db, user_id)
            if suggestion.type == COACHING_CHECK_BACK
            and (suggestion.parsed_data or {}).get("task_id") == task.id
        ),
        None,
    )
    if existing is not None:
        if not is_expired(existing, on):
            return existing
        _stamp_expired(existing, on)

    if not await _has_capacity(db, user_id, on):
        logger.info("Coaching bell at capacity; not raising check-back user=%s", user_id)
        return None

    parsed: dict[str, Any] = {
        "task_id": task.id,
        "what": task.title,
        "due_at": task.due_date.isoformat() if task.due_date else None,
        # The item is stale the day after it is raised. A raise that lands late
        # (the job missed the day after the due date) is still visible for that
        # day, rather than being born expired.
        "expires_at": on.isoformat(),
        "signal_kind": CHECK_BACK_SIGNAL_KIND,
        "allowed_outcomes": list(ALLOWED_OUTCOMES),
        "one_tap_done": True,
        "delivery": delivery,
    }
    suggestion = Suggestion(
        user_id=user_id,
        type=COACHING_CHECK_BACK,
        body_text=check_back_body(task.title),
        parsed_data=parsed,
        input_source_id=task.source_id,
        goal_id=task.goal_id,
    )
    _add(db, suggestion)
    await db.flush()
    logger.info("Coaching check-back raised user=%s task=%s", user_id, task.id)
    return suggestion


async def create_coaching_offer(
    db: AsyncSession,
    user_id: str,
    *,
    signal_kind: str,
    what: str,
    body_text: str,
    ref_type: str | None = None,
    ref_id: str | None = None,
    proposal: str | None = None,
    today: date | None = None,
) -> Suggestion | None:
    """Stage a plan-change offer from a detector's signal.

    The detector owns the wording (``Signal.question``) and the signal identity;
    dedupe is ``(signal_kind, ref_type, ref_id)`` while pending, so one signal
    cannot fill the bell with the same offer twice.
    """
    if not signal_kind.strip() or not body_text.strip():
        raise ValueError("An offer needs a signal kind and the coach's wording.")
    if (ref_type is None) != (ref_id is None):
        raise ValueError("ref_type and ref_id must be set together.")
    on = today if today is not None else await user_today(db, user_id)

    for suggestion in await _pending_coaching(db, user_id):
        if suggestion.type != COACHING_OFFER or is_expired(suggestion, on):
            continue
        parsed = suggestion.parsed_data or {}
        if (
            parsed.get("signal_kind") == signal_kind
            and parsed.get("ref_type") == ref_type
            and parsed.get("ref_id") == ref_id
        ):
            return suggestion

    if not await _has_capacity(db, user_id, on):
        logger.info("Coaching bell at capacity; not staging offer user=%s", user_id)
        return None

    parsed = {
        "signal_kind": signal_kind,
        "what": what,
        "proposal": proposal,
        "ref_type": ref_type,
        "ref_id": ref_id,
        "expires_at": (on + timedelta(days=OFFER_TTL_DAYS)).isoformat(),
    }
    suggestion = Suggestion(
        user_id=user_id,
        type=COACHING_OFFER,
        body_text=body_text,
        parsed_data=parsed,
    )
    _add(db, suggestion)
    await db.flush()
    logger.info("Coaching offer staged user=%s signal=%s", user_id, signal_kind)
    return suggestion
