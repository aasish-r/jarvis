"""Coaching bell items: check-backs, candidates and offers (#179).

Ruling 20 and HANDOFF §10 blocker 3: the coach's non-urgent agenda is a
``Suggestion`` — never a notification kind, never a second inbox, never a push.
Three types share this module:

- ``coaching_check_back`` — a due promise asking what happened. Opening it seeds
  the conversation; answering it resolves the commitment. The row itself is
  created by the delivery slice (#183); this module owns its shape, copy,
  ordering and expiry, plus the seeded-message seam.
- ``coaching_candidate`` — an ambiguous journal intention ("did you mean this as
  a promise?"). Approving it creates the commitment.
- ``coaching_offer`` — a signal-driven plan change offered as a conversation.

Everything here is stored in the existing ``Suggestion`` row: the coaching
fields live in ``parsed_data``, so this slice needs no migration. Reads stay
honest — an expired coaching item is hidden rather than shown stale — and no
code path creates a ``Notification`` or writes commitment signal state (#183).
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import today as user_today
from app.domains.coaching.models import Commitment
from app.domains.coaching.signals import COMMITMENT_DUE_SIGNAL_KIND
from app.domains.suggestions.models import Suggestion

logger = logging.getLogger(__name__)

COACHING_CHECK_BACK = "coaching_check_back"
COACHING_CANDIDATE = "coaching_candidate"
COACHING_OFFER = "coaching_offer"

COACHING_TYPES: tuple[str, ...] = (
    COACHING_CHECK_BACK,
    COACHING_CANDIDATE,
    COACHING_OFFER,
)

# Bell order (lowest first). Everything non-coaching keeps today's newest-first
# order after the three coaching ranks.
CHECK_BACK_RANK = 0
CANDIDATE_RANK = 1
OFFER_RANK = 2
DEFAULT_RANK = 3

_RANKS = {
    COACHING_CHECK_BACK: CHECK_BACK_RANK,
    COACHING_CANDIDATE: CANDIDATE_RANK,
    COACHING_OFFER: OFFER_RANK,
}

# The signal kind a check-back is the bell form of (#177's instant allowlist).
CHECK_BACK_SIGNAL_KIND = COMMITMENT_DUE_SIGNAL_KIND
CANDIDATE_SIGNAL_KIND = "journal_candidate"
DEFAULT_OFFER_SIGNAL_KIND = "plan_offer"

# A check-back may be answered with any terminal commitment outcome.
ALLOWED_OUTCOMES: tuple[str, ...] = ("kept", "moved", "dropped")

# The bell form of a check-back: a priority item on its first raise, an ordinary
# bell item once the signal was ignored (the digest never carries one, #183).
CHECK_BACK_DELIVERIES: tuple[str, ...] = ("priority_bell", "bell")

# Expiry is a user-local date, inclusive: the item is stale the next day.
CANDIDATE_TTL_DAYS = 14
OFFER_TTL_DAYS = 7

# The coach speaks rarely: at most this many pending coaching items at once.
# No queue and no eviction — a creator simply returns None past the cap.
MAX_PENDING_COACHING = 5


def is_coaching(suggestion_type: str | None) -> bool:
    return suggestion_type in COACHING_TYPES


def bell_rank(suggestion_type: str | None) -> int:
    """The bell rank for a suggestion type; non-coaching sorts after coaching."""
    if suggestion_type is None:
        return DEFAULT_RANK
    return _RANKS.get(suggestion_type, DEFAULT_RANK)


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
    return sorted(newest_first, key=lambda suggestion: bell_rank(suggestion.type))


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
    """Deterministic check-back copy: quotes the promise, asks rather than asserts."""
    return f"You said “{what.strip()}”. How did it go?"


def candidate_body(quote: str) -> str:
    """Candidates say "you wrote", never "you promised" (Ruling 9)."""
    return f"You wrote: “{quote.strip()}” — did you mean that as a promise?"


def one_tap_done_for(commitment: Commitment) -> bool:
    """Computed from the commitment's ref, never chosen by the model.

    A linked task or slot can be completed by the one-tap Done action; a bare
    or goal promise needs the conversation.
    """
    return commitment.ref_type in ("task", "slot") and commitment.ref_id is not None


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
    commitment: Commitment,
    *,
    today: date | None = None,
    delivery: str = "priority_bell",
) -> Suggestion | None:
    """Raise (or refresh) the check-back for one open commitment.

    The delivery slice (#183) calls this on the commitment's check-back date.
    At most one pending check-back exists per commitment; a second call for the
    same commitment-day is idempotent, and a stale pending row is hidden and
    replaced rather than duplicated. ``delivery`` is the computed bell form —
    priority on the first raise, ordinary after an ignore — never a push.
    """
    if commitment.user_id != user_id:
        raise ValueError("Commitment belongs to another user.")
    if commitment.status != "open":
        raise ValueError("Only an open commitment can raise a check-back.")
    if delivery not in CHECK_BACK_DELIVERIES:
        raise ValueError(f"Unknown check-back delivery: {delivery!r}")
    on = today if today is not None else await user_today(db, user_id)

    existing = next(
        (
            suggestion
            for suggestion in await _pending_coaching(db, user_id)
            if suggestion.type == COACHING_CHECK_BACK
            and (suggestion.parsed_data or {}).get("commitment_id") == commitment.id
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
        "commitment_id": commitment.id,
        "what": commitment.what,
        "due_at": commitment.due_at.isoformat() if commitment.due_at else None,
        "check_back_at": commitment.check_back_at.isoformat(),
        # The item is stale the day after it is raised. A raise that lands late
        # (the job missed the check-back day) is still visible for that day,
        # rather than being born expired.
        "expires_at": max(commitment.check_back_at, on).isoformat(),
        "signal_kind": CHECK_BACK_SIGNAL_KIND,
        "allowed_outcomes": list(ALLOWED_OUTCOMES),
        "one_tap_done": one_tap_done_for(commitment),
        "delivery": delivery,
    }
    suggestion = Suggestion(
        user_id=user_id,
        type=COACHING_CHECK_BACK,
        body_text=check_back_body(commitment.what),
        parsed_data=parsed,
        input_source_id=commitment.source_id,
        goal_id=commitment.ref_id if commitment.ref_type == "goal" else None,
    )
    _add(db, suggestion)
    await db.flush()
    logger.info("Coaching check-back raised user=%s commitment=%s", user_id, commitment.id)
    return suggestion


async def create_coaching_candidate(
    db: AsyncSession,
    user_id: str,
    *,
    input_source_id: str,
    quote: str,
    what: str,
    source_date: date,
    today: date | None = None,
) -> Suggestion | None:
    """Stage an ambiguous journal intention as a one-tap candidate.

    #181's journal mining calls this; the deterministic extraction is not part
    of this slice. Dedupe is ``(journal source, quote)`` while pending.
    """
    if not quote.strip() or not what.strip():
        raise ValueError("A candidate needs both the quote and what it would commit to.")
    on = today if today is not None else await user_today(db, user_id)

    for suggestion in await _pending_coaching(db, user_id):
        if suggestion.type != COACHING_CANDIDATE or is_expired(suggestion, on):
            continue
        parsed = suggestion.parsed_data or {}
        if suggestion.input_source_id == input_source_id and parsed.get("quote") == quote:
            return suggestion

    if not await _has_capacity(db, user_id, on):
        logger.info("Coaching bell at capacity; not staging candidate user=%s", user_id)
        return None

    parsed = {
        "quote": quote,
        "what": what,
        "source_date": source_date.isoformat(),
        "signal_kind": CANDIDATE_SIGNAL_KIND,
        "expires_at": (on + timedelta(days=CANDIDATE_TTL_DAYS)).isoformat(),
    }
    suggestion = Suggestion(
        user_id=user_id,
        type=COACHING_CANDIDATE,
        body_text=candidate_body(quote),
        parsed_data=parsed,
        input_source_id=input_source_id,
    )
    _add(db, suggestion)
    await db.flush()
    logger.info("Coaching candidate staged user=%s source=%s", user_id, input_source_id)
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
