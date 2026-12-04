"""The Focus page's read model (#557): one week or month of focus.

Contract only (T1). T2 implements ``get_focus_week`` and the target offer behind
the shapes in ``schemas.py``; until then the routes answer 501. The "why" themes
and pause counts come from ``pause.theme_summary`` (T3).

Mental never reads coaching: this week's change and the "Next to try" pattern are
coaching's endpoints (``/api/coaching/focus/*``), which read mental instead.
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.mental.schemas import (
    FocusPeriod,
    FocusTargetAcceptRequest,
    FocusTargetAcceptResponse,
    FocusWeekResponse,
)


def period_bounds(start: date, period: FocusPeriod) -> tuple[date, date]:
    """The period containing ``start``: its Monday–Sunday week or calendar month."""
    if period == "month":
        first = start.replace(day=1)
        next_first = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
        return first, next_first - timedelta(days=1)
    monday = start - timedelta(days=start.weekday())
    return monday, monday + timedelta(days=6)


async def get_focus_week(
    db: AsyncSession, user_id: str, start: date, period: FocusPeriod
) -> FocusWeekResponse:
    """Everything the Focus page draws for the period containing ``start``."""
    raise NotImplementedError("focus-week read model lands in #557 T2")


async def accept_target(
    db: AsyncSession, user_id: str, request: FocusTargetAcceptRequest
) -> FocusTargetAcceptResponse:
    """Edit the focus-target Memory rule to the offered minutes; only on this call.

    Raises ``ValueError`` when the request does not match the current offer.
    """
    raise NotImplementedError("target offer lands in #557 T2")
