"""Money questions in the bell: raise and resolve ``finance_review`` items.

The bell is the one inbox, so the open Money questions
(``review_queue.open_questions``) are mirrored into a few ordinary
``Suggestion`` rows of type ``finance_review``. Opening one seeds a
Conversation (the bell only pulls) where the owner taps an answer or says it in
their own words. The question lives on the ledger row; the bell item is only a
pointer to it, so this needs no migration.

``service._sync_bell`` runs :func:`sync_review_bell` after every ledger write —
an answer on Money or in chat, a rule re-apply, pairing, a delete, an archive,
capture staging a row — so the mirror is a reconcile, not an event log:

- **Keyed, no duplicates.** One item per question, keyed ``(ref_type, ref_id)``
  in ``parsed_data``: the account for an account question, the row otherwise
  (a payee group's oldest row; its ``waiting_count`` is the group's size).
  Re-running never adds a second item for a key (a stray duplicate is resolved).
- **Self-resolving.** An item whose question is gone is resolved by the system:
  ``approved`` when it was answered, ``dismissed`` when its row or account went
  away; ``parsed_data.resolved_by = "system"`` marks it.
- **Never floods.** At most ``MAX_MONEY_ITEMS`` are pending at once. Account
  questions always get an item (there are few, and each one unblocks every row
  waiting on it); row questions fill the remaining slots in review order. A
  raised item keeps its slot until it resolves (no churn). Every item carries
  ``queue_remaining`` — the open questions the bell does not show — so the bell
  says "N more on Money" instead of listing a backfill.
- **The owner's "not now" sticks.** An item the owner dismissed is not raised
  again for that key; the question stays on Money's "Needs a look".
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import add_pre_commit_hook
from app.core.effects import EffectResource, write_effect
from app.domains.finance.models import FinanceAccount, FinanceTransaction
from app.domains.finance.money import format_inr
from app.domains.finance.review_queue import OpenQuestion, open_questions
from app.domains.suggestions.finance_review import FINANCE_REVIEW
from app.domains.suggestions.models import Suggestion

logger = logging.getLogger(__name__)

#: The most Money items pending in the bell at once. Account questions are
#: always raised; row questions fill the rest. The remainder waits on Money.
MAX_MONEY_ITEMS = 3

#: ``parsed_data["resolved_by"]`` on an item the sync resolved. An item the owner
#: dismissed has no marker, which is how the sync knows not to raise it again.
RESOLVED_BY_SYSTEM = "system"


def mark_review_bell_stale(db: AsyncSession, user_id: str) -> None:
    """Reconcile the owner's Money bell once, just before this transaction commits.

    The ledger write path calls this instead of reconciling per write, so a
    backfill staging 1,500 rows in one transaction costs one reconcile, and an
    edit that cannot change a question does not mark at all.
    """

    async def _reconcile(session: AsyncSession) -> None:
        # Flush the ledger's own pending writes first, outside the guard: a
        # failing ledger flush must surface as itself, not be logged as a bell
        # failure and resurface as a PendingRollbackError at commit.
        await session.flush()
        try:
            async with session.begin_nested():
                await sync_review_bell(session, user_id)
        except Exception:  # noqa: BLE001 - the bell must never cost a ledger commit
            logger.exception("Money bell sync failed user=%s", user_id)

    add_pre_commit_hook(db, ("finance_review_bell", user_id), _reconcile)


def _key(suggestion: Suggestion) -> tuple[str, str]:
    parsed = suggestion.parsed_data or {}
    return (str(parsed.get("ref_type") or ""), str(parsed.get("ref_id") or ""))


def body_for(question: OpenQuestion) -> str:
    """The bell line: the question itself, plus how much its answer settles."""
    if question.kind == "account":
        count = question.waiting_count
        noun = "payment waits" if count == 1 else "payments wait"
        return f"{question.question} {count} {noun} on this."
    body = (
        question.question
        or f"{format_inr(question.amount_minor)} on {question.occurred_on:%d %b} needs a look."
    )
    if question.waiting_count > 1:
        body += f" …and {question.waiting_count - 1} more for this payee."
    return body


def parsed_for(question: OpenQuestion, *, queue_remaining: int) -> dict[str, Any]:
    return {
        "ref_type": question.kind,
        "ref_id": question.ref_id,
        "transaction_id": question.transaction_id,
        "account_id": question.account_id,
        "question": question.question,
        "waiting_count": question.waiting_count,
        "amount_minor": question.amount_minor,
        "occurred_on": question.occurred_on.isoformat(),
        "queue_remaining": queue_remaining,
    }


async def _resolution(db: AsyncSession, user_id: str, key: tuple[str, str]) -> str:
    """``approved`` when the question was answered, ``dismissed`` when it went away."""
    ref_type, ref_id = key
    if ref_type == "account":
        account = (
            await db.execute(
                select(FinanceAccount).where(
                    FinanceAccount.user_id == user_id, FinanceAccount.id == ref_id
                )
            )
        ).scalar_one_or_none()
        answered = account is not None and not account.is_archived and not account.discovered
        return "approved" if answered else "dismissed"
    row = (
        await db.execute(
            select(FinanceTransaction).where(
                FinanceTransaction.user_id == user_id, FinanceTransaction.id == ref_id
            )
        )
    ).scalar_one_or_none()
    answered = row is not None and row.deleted_at is None and row.status == "posted"
    return "approved" if answered else "dismissed"


def _resolve(suggestion: Suggestion, status: str) -> None:
    suggestion.status = status
    suggestion.resolved_at = datetime.now(UTC)
    # Reassign (not mutate) so the JSON column sees the change.
    suggestion.parsed_data = {**(suggestion.parsed_data or {}), "resolved_by": RESOLVED_BY_SYSTEM}


async def sync_review_bell(db: AsyncSession, user_id: str) -> bool:
    """Reconcile the owner's Money bell items with the open questions.

    Resolves items whose question is gone (and any duplicate key), raises items
    for unmirrored questions up to the cap, then refreshes every pending item's
    wording and ``queue_remaining`` (an account's waiting count grows as rows
    arrive). Returns whether anything changed; the ``suggestions`` effect is
    only declared then.
    """
    questions = await open_questions(db, user_id)
    by_key = {question.key: question for question in questions}
    # Pending items, plus the history of the keys still open (an owner's
    # dismissal, or a resolved item to re-open) — never the whole history.
    relevant = Suggestion.status == "pending"
    if questions:
        open_ids = sorted({question.ref_id for question in questions})
        relevant = or_(relevant, Suggestion.parsed_data["ref_id"].as_string().in_(open_ids))
    existing = (
        (
            await db.execute(
                select(Suggestion)
                .where(
                    Suggestion.user_id == user_id,
                    Suggestion.type == FINANCE_REVIEW,
                    relevant,
                )
                .order_by(Suggestion.created_at, Suggestion.id)
            )
        )
        .scalars()
        .all()
    )
    if not questions and not any(item.status == "pending" for item in existing):
        return False
    owner_dismissed = {
        _key(suggestion)
        for suggestion in existing
        if suggestion.status == "dismissed"
        and (suggestion.parsed_data or {}).get("resolved_by") != RESOLVED_BY_SYSTEM
    }
    # A question that comes back (an undone answer, a restored row) re-opens the
    # item the system resolved for it rather than adding a second row.
    resolved_by_system = {
        _key(suggestion): suggestion
        for suggestion in existing
        if suggestion.status != "pending"
        and (suggestion.parsed_data or {}).get("resolved_by") == RESOLVED_BY_SYSTEM
    }

    changed = False
    live: list[Suggestion] = []
    mirrored: set[tuple[str, str]] = set()
    for suggestion in existing:
        if suggestion.status != "pending":
            continue
        key = _key(suggestion)
        if key not in by_key or key in mirrored:
            status = "dismissed" if key in mirrored else await _resolution(db, user_id, key)
            _resolve(suggestion, status)
            changed = True
            continue
        mirrored.add(key)
        live.append(suggestion)

    for question in questions:
        if question.key in mirrored or question.key in owner_dismissed:
            continue
        if question.kind == "row" and len(live) >= MAX_MONEY_ITEMS:
            # Row questions come after every account question, so none fits.
            break
        suggestion = resolved_by_system.get(question.key)
        if suggestion is None:
            suggestion = Suggestion(user_id=user_id, type=FINANCE_REVIEW, body_text="")
            db.add(suggestion)
        suggestion.status = "pending"
        suggestion.resolved_at = None
        # The key is read back below to refresh the row like the others.
        suggestion.parsed_data = {"ref_type": question.kind, "ref_id": question.ref_id}
        live.append(suggestion)
        mirrored.add(question.key)
        changed = True

    remaining = max(len(questions) - len(live), 0)
    for suggestion in live:
        question = by_key[_key(suggestion)]
        body = body_for(question)
        parsed = parsed_for(question, queue_remaining=remaining)
        if suggestion.body_text != body or (suggestion.parsed_data or {}) != parsed:
            suggestion.body_text = body
            suggestion.parsed_data = parsed
            changed = True

    if changed:
        await db.flush()
        write_effect(EffectResource.suggestions)
        logger.info(
            "Money bell synced user=%s pending=%d open=%d", user_id, len(live), len(questions)
        )
    return changed


__all__ = [
    "MAX_MONEY_ITEMS",
    "RESOLVED_BY_SYSTEM",
    "body_for",
    "mark_review_bell_stale",
    "parsed_for",
    "sync_review_bell",
]
