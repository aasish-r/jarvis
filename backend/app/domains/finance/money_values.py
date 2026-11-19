"""Purchase comments become money values (ADR-0048 addendum).

An Expense's Note is the owner's comment on a purchase. When it states a durable
spending value ("happy paying 4k vs my usual 2k for special-occasion clothes"), a
cheap structured LLM task distils it into a ``money`` Memory linked to the Expense
and the drawer shows it as a "Remembered" receipt the owner can forget. Ordinary
comments ("for Riya's birthday") produce nothing.

Two halves live here:

* **Write side**: a Note write marks the Expense (``mark_note_changed``); the
  work runs after the transaction commits (``add_post_commit_hook``), so a slow or
  failing model call can never lose the Note. ``reconcile_note_value`` keeps the
  linked Memory in step: created, updated when the Note changes, forgotten when it
  is cleared or stops stating a value. REST and the Assistant share this path.
* **Read side**: ``advice_context`` gives the Assistant what it needs to advise on
  a purchase: the relevant money values and the owner's usual price (median My
  share) for the Head, tag or payee.
"""

from __future__ import annotations

import logging
import statistics
from collections.abc import Sequence
from datetime import datetime
from functools import partial

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import get_llm_client
from app.ai.money_value_extractor import MoneyValueExtractor
from app.config import settings
from app.core.db import add_post_commit_hook
from app.domains.finance.models import FinanceHead, FinanceTransaction
from app.domains.finance.money import format_inr
from app.domains.memory import service as memory_service
from app.domains.memory.models import Memory

logger = logging.getLogger(__name__)

REF_TYPE = "finance_transaction"
MEMORY_CATEGORY = "money"
MEMORY_SOURCE = "finance_note"

# "All money values if few": at or under this many, the Assistant gets every one.
_ALL_IF_FEW = 8
# A usual price needs more than one purchase behind it, over a bounded window.
_MIN_BASELINE_ROWS = 2
_BASELINE_WINDOW = 200
_MAX_TAG_BASELINES = 3


# --- Write side ---------------------------------------------------------------


def mark_note_changed(db: AsyncSession, user_id: str, transaction_id: str) -> None:
    """After this transaction commits, re-read the Expense's Note for a money value."""
    add_post_commit_hook(
        db,
        ("money-note", transaction_id),
        partial(_reconcile_hook, user_id=user_id, transaction_id=transaction_id),
    )


async def _reconcile_hook(db: AsyncSession, *, user_id: str, transaction_id: str) -> None:
    await reconcile_note_value(db, user_id=user_id, transaction_id=transaction_id)


async def _expense_context(db: AsyncSession, row: FinanceTransaction) -> dict:
    head = (
        (await db.execute(select(FinanceHead.name).where(FinanceHead.id == row.head_id))).scalar()
        if row.head_id
        else None
    )
    return {
        "amount": format_inr(row.amount_minor),
        "my_share": format_inr(row.my_share_minor),
        "head": head,
        "merchant": row.merchant or row.counterparty,
        "title": row.title,
        "tags": list(row.tags or []),
    }


async def reconcile_note_value(
    db: AsyncSession, *, user_id: str, transaction_id: str, llm=None
) -> None:
    """Bring the Expense's linked money Memory in step with its current Note.

    Owner-scoped. Clearing the Note forgets the linked value without a model call;
    a Note that no longer states one forgets it too; a new one is remembered
    (idempotent on the distilled text) and an edited one rewrites the linked
    Memory. ``memory_enabled`` off pauses new values; what is already linked still
    follows its Note down. Commits its own writes (it runs after the caller's).
    """
    row = (
        await db.execute(
            select(FinanceTransaction).where(
                FinanceTransaction.id == transaction_id,
                FinanceTransaction.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return
    linked = (await memory_service.active_by_source_refs(db, user_id, REF_TYPE, [row.id])).get(
        row.id
    )
    note = (row.note or "").strip()
    if not note:
        if linked is not None:
            await memory_service.forget_memory(db, linked)
            await db.commit()
        return
    if linked is None and not await memory_service.get_memory_enabled_for_user(db, user_id):
        return

    extractor = MoneyValueExtractor(llm or get_llm_client(model=settings.simple_model))
    value = await extractor.extract(await _expense_context(db, row), note)
    if value is None:
        if linked is not None:
            await memory_service.forget_memory(db, linked)
            await db.commit()
        return
    if linked is not None:
        if memory_service.normalize_text(linked.text) != memory_service.normalize_text(value):
            await memory_service.update_memory(db, linked, {"text": value})
    else:
        await memory_service.remember(
            db,
            user_id,
            {"text": value, "category": MEMORY_CATEGORY, "source": MEMORY_SOURCE},
            source_ref=(REF_TYPE, row.id),
        )
    await db.commit()
    logger.info("Money value kept from purchase comment expense=%s", row.id)


async def remembered_for(
    db: AsyncSession, user_id: str, transaction_ids: Sequence[str]
) -> dict[str, tuple[str, str]]:
    """``{expense id: (memory id, text)}`` for the Expenses that have an active value."""
    found = await memory_service.active_by_source_refs(db, user_id, REF_TYPE, list(transaction_ids))
    return {key: (memory.id, memory.text) for key, memory in found.items()}


# --- Read side ----------------------------------------------------------------


class UsualPrice(BaseModel):
    scope: str
    """``head``, ``tag`` or ``payee``."""
    label: str
    """The Head, tag or payee the median is for."""
    median_label: str
    """Indian-grouped median My share, e.g. "₹2,000"."""
    median_minor: int
    count: int
    """Purchases behind the median."""
    skipped_waiting: int = 0
    """Waiting (needs-review) expenses in the same scope that the median left out:
    it is proven-only. When non-zero, say so ("usual ₹2,000; 4 waiting payments
    not counted")."""


class MoneyAdvice(BaseModel):
    money_values: list[str]
    """What the owner has said they value or will pay, to weigh a purchase against."""
    usual_prices: list[UsualPrice]


def _tokens(labels: Sequence[str | None]) -> set[str]:
    words: set[str] = set()
    for label in labels:
        for word in (label or "").casefold().replace("-", " ").split():
            if len(word) >= 3:
                words.add(word)
    return words


async def _money_values(db: AsyncSession, user_id: str, labels: Sequence[str | None]) -> list[str]:
    memories = await memory_service.active_by_category(db, user_id, MEMORY_CATEGORY)
    if len(memories) <= _ALL_IF_FEW:
        return [memory.text for memory in memories]
    words = _tokens(labels)
    matched = [m.text for m in memories if words and any(w in m.text.casefold() for w in words)]
    return (matched or [memory.text for memory in memories])[:_ALL_IF_FEW]


async def _count_waiting(
    db: AsyncSession,
    user_id: str,
    head_id: str | None,
    tag: str | None,
    payee: str | None,
    exclude_id: str | None,
) -> int:
    """Waiting expenses in the same scope as a median (which only reads posted rows)."""
    from app.domains.finance import service  # lazy: the service marks notes through this module

    conditions = service._transaction_conditions(
        user_id, direction="expense", status="needs_review", head_id=head_id, tag=tag
    )
    if payee:
        conditions.append(func.lower(FinanceTransaction.merchant) == payee.strip().casefold())
    if exclude_id:
        conditions.append(FinanceTransaction.id != exclude_id)
    return int(
        (
            await db.execute(
                select(func.count()).select_from(FinanceTransaction).where(*conditions)
            )
        ).scalar_one()
    )


async def _median_for(
    db: AsyncSession,
    user_id: str,
    scope: str,
    label: str,
    *,
    head_id: str | None = None,
    tag: str | None = None,
    payee: str | None = None,
    exclude_id: str | None = None,
) -> UsualPrice | None:
    from app.domains.finance import service  # lazy: the service marks notes through this module

    conditions = service._transaction_conditions(
        user_id, direction="expense", status="posted", head_id=head_id, tag=tag
    )
    if payee:
        conditions.append(func.lower(FinanceTransaction.merchant) == payee.strip().casefold())
    if exclude_id:
        conditions.append(FinanceTransaction.id != exclude_id)
    shares = list(
        (
            await db.execute(
                select(FinanceTransaction.my_share_minor)
                .where(*conditions)
                .order_by(FinanceTransaction.occurred_on.desc())
                .limit(_BASELINE_WINDOW)
            )
        ).scalars()
    )
    if len(shares) < _MIN_BASELINE_ROWS:
        return None
    median = int(round(statistics.median(shares)))
    return UsualPrice(
        scope=scope,
        label=label,
        median_label=format_inr(median),
        median_minor=median,
        count=len(shares),
        skipped_waiting=await _count_waiting(db, user_id, head_id, tag, payee, exclude_id),
    )


async def advice_context(
    db: AsyncSession,
    user_id: str,
    *,
    heads: Sequence[tuple[str, str]] = (),
    tags: Sequence[str] = (),
    payee: str | None = None,
    exclude_id: str | None = None,
) -> MoneyAdvice:
    """The money values and usual prices that bear on some Heads, tags or a payee.

    ``heads`` is ``(head id, head name)`` pairs. A usual price is the median My
    share of the owner's posted Expenses in that scope (at least two of them);
    ``exclude_id`` leaves out the purchase being judged. Owner-scoped.
    """
    labels = [name for _, name in heads] + list(tags) + [payee]
    usual: list[UsualPrice | None] = []
    for head_id, name in heads:
        usual.append(
            await _median_for(db, user_id, "head", name, head_id=head_id, exclude_id=exclude_id)
        )
    for tag in list(tags)[:_MAX_TAG_BASELINES]:
        usual.append(await _median_for(db, user_id, "tag", tag, tag=tag, exclude_id=exclude_id))
    if payee:
        usual.append(
            await _median_for(db, user_id, "payee", payee, payee=payee, exclude_id=exclude_id)
        )
    return MoneyAdvice(
        money_values=await _money_values(db, user_id, labels),
        usual_prices=[price for price in usual if price is not None],
    )


async def forget_for_transaction(
    db: AsyncSession, user_id: str, transaction: FinanceTransaction
) -> None:
    """An Expense moved to the bin takes its active value with it.

    Each forgotten fact is stamped with the Expense's ``deleted_at`` so
    ``restore_for_transaction`` can tell this forget from the owner's own (the receipt's
    X): only the former is undone. Flushes; the caller's commit saves it.
    """
    linked = (
        await memory_service.active_by_source_refs(db, user_id, REF_TYPE, [transaction.id])
    ).get(transaction.id)
    if linked is None:
        return
    await memory_service.forget_memory(db, linked)
    linked.forgotten_at = transaction.deleted_at
    await db.flush()


async def restore_for_transaction(
    db: AsyncSession, user_id: str, transaction: FinanceTransaction, deleted_at: datetime | None
) -> None:
    """Bring back exactly the values the delete (stamped ``deleted_at``) forgot."""
    if deleted_at is None:
        return
    result = await db.execute(
        select(Memory).where(
            Memory.user_id == user_id,
            Memory.status == "forgotten",
            Memory.source_ref_type == REF_TYPE,
            Memory.source_ref_id == transaction.id,
            Memory.forgotten_at == deleted_at,
        )
    )
    for memory in result.scalars().all():
        await memory_service.restore_memory(db, memory)
