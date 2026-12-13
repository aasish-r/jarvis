"""The Money page's "one occasion?" card (#574): a derived read, no stored question.

When one day has five or more spending rows with no Tag, Money offers to name
the day ("5 payments on Sat 12 Dec evening, one occasion?"). Nothing is stored
but the owner's "Not together", kept per day in ``UserSettings``.

Payments carry a date and no time of day, so the label's "evening" is the
product's wording for a day's cluster of payments, not a measured fact; the
Assistant's reply says it matched by date.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance.models import FinanceTransaction

MIN_PAYMENTS = 5
LOOKBACK_DAYS = 31


class OccasionCard(BaseModel):
    day: date
    count: int
    total_minor: int
    question: str
    """"5 payments on Sat 12 Dec evening, one occasion?"."""
    reference: str
    """What "Name it" puts in the Jarvis box: "5 payments · Sat 12 Dec evening"."""


def day_label(day: date) -> str:
    return f"{day:%a} {day.day} {day:%b}"


async def occasion_cards(
    db: AsyncSession, user_id: str, *, today: date, dismissed: set[str]
) -> list[OccasionCard]:
    """Days in the last month with 5+ untagged spending rows, newest first."""
    rows = (
        await db.execute(
            select(FinanceTransaction).where(
                FinanceTransaction.user_id == user_id,
                FinanceTransaction.deleted_at.is_(None),
                FinanceTransaction.direction == "expense",
                FinanceTransaction.status != "needs_review",
                FinanceTransaction.occurred_on >= today - timedelta(days=LOOKBACK_DAYS),
                FinanceTransaction.occurred_on <= today,
            )
        )
    ).scalars()
    by_day: dict[date, list[FinanceTransaction]] = defaultdict(list)
    for row in rows:
        if not row.tags:
            by_day[row.occurred_on].append(row)
    cards = []
    for day, group in sorted(by_day.items(), reverse=True):
        if len(group) < MIN_PAYMENTS or day.isoformat() in dismissed:
            continue
        label = f"{day_label(day)} evening"
        cards.append(
            OccasionCard(
                day=day,
                count=len(group),
                total_minor=sum(row.my_share_minor for row in group),
                question=f"{len(group)} payments on {label}, one occasion?",
                reference=f"{len(group)} payments · {label}",
            )
        )
    return cards
