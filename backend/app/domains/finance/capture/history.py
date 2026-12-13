"""Payee history: what the owner's posted rows already say about a payee.

A payee the owner has booked many times, the same way, is answered. When capture
doubts only the type or its own confidence (``low_confidence`` / ``type_unclear``),
or only the paying account (``no_account``), the posted history settles it the
way an owner payee rule would. Rules always win (the caller asks them first);
history never overrides proof the capture carries (a type conflict, a refund, a
transfer): the caller only asks when those doubts are not open.

Thresholds are named constants; the reasons are in the finance README.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance.models import FinanceAccount, FinanceTransaction
from app.domains.finance.normalize import payee_match_key

# Fewer posted rows than this is an anecdote, not a habit.
MIN_HISTORY_ROWS = 3
# Share of the payee's posted rows that must agree. 80% tolerates one stray row
# in five (a refund, a one-off) but not a real split such as 2 income + 2 expense.
AGREEMENT = 0.8
# History may only settle these types; transfers, investments and family moves
# are decided by own-money rules, never by habit.
SETTLED_TYPES = frozenset({"expense", "income"})

_TOKEN_RE = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class _Row:
    direction: str
    head_id: str | None
    account_id: str | None


def _keys(*payees: str | None) -> set[str]:
    return {key for key in (payee_match_key(p) for p in payees) if key}


def _dominant(values: list[str | None], total: int) -> str | None:
    """The one non-null value held by at least ``AGREEMENT`` of ``total`` rows."""
    counts = Counter(value for value in values if value)
    if not counts:
        return None
    value, count = counts.most_common(1)[0]
    return value if count >= AGREEMENT * total else None


async def posted_rows(
    db: AsyncSession, user_id: str, counterparty: str | None, merchant: str | None
) -> list[_Row]:
    """The owner's posted, undeleted rows for the same payee match key."""
    keys = _keys(counterparty, merchant)
    if not keys:
        return []
    # Narrow in SQL on the longest word of each key, then compare keys exactly.
    clauses = []
    for key in keys:
        token = max(_TOKEN_RE.findall(key), key=len, default="")
        if len(token) >= 3:
            clauses.append(
                func.lower(FinanceTransaction.counterparty).icontains(token, autoescape=True)
            )
            clauses.append(
                func.lower(FinanceTransaction.merchant).icontains(token, autoescape=True)
            )
    if not clauses:
        return []
    result = await db.execute(
        select(
            FinanceTransaction.counterparty,
            FinanceTransaction.merchant,
            FinanceTransaction.direction,
            FinanceTransaction.head_id,
            FinanceTransaction.account_id,
        ).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.status == "posted",
            FinanceTransaction.deleted_at.is_(None),
            or_(*clauses),
        )
    )
    return [
        _Row(direction, head_id, account_id)
        for row_counterparty, row_merchant, direction, head_id, account_id in result.all()
        if keys & _keys(row_counterparty, row_merchant)
    ]


@dataclass(frozen=True)
class Habit:
    booking_type: str
    head_id: str


def habit(rows: list[_Row], valid_heads: set[str]) -> Habit | None:
    """The type and Head the payee's history agrees on, or ``None``."""
    if len(rows) < MIN_HISTORY_ROWS:
        return None
    booking_type = _dominant([r.direction for r in rows], len(rows))
    if booking_type not in SETTLED_TYPES:
        return None
    same = [r for r in rows if r.direction == booking_type]
    head_id = _dominant([r.head_id for r in same], len(same))
    if head_id is None or head_id not in valid_heads:
        return None
    return Habit(booking_type, head_id)


async def habit_account(
    db: AsyncSession,
    user_id: str,
    rows: list[_Row],
    *,
    booking_type: str | None,
    account_kind: str | None,
    institution: str | None,
) -> FinanceAccount | None:
    """The one active, confirmed account most of the payee's history was paid from."""
    same = [r for r in rows if booking_type is None or r.direction == booking_type]
    if len(same) < MIN_HISTORY_ROWS:
        return None
    account_id = _dominant([r.account_id for r in same], len(same))
    if account_id is None:
        return None
    account = (
        await db.execute(
            select(FinanceAccount).where(
                FinanceAccount.id == account_id,
                FinanceAccount.user_id == user_id,
                FinanceAccount.is_archived.is_(False),
                FinanceAccount.discovered.is_(False),
            )
        )
    ).scalar_one_or_none()
    if account is None or account.kind not in ("bank", "credit_card"):
        return None
    if account_kind and account.kind != account_kind:
        return None
    if institution and account.institution and account.institution != institution:
        return None
    return account
