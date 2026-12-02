"""Condition and Cycle cards (#555 T3).

Contract: one card per open, unmerged health issue (key ``condition:<id>``),
resolved issue titles in ``resolved``, and the Cycle card only when imported cycle
data exists and ``scope.period_visible``. Stub until T3 lands.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.health.page.contract import BuiltCards, PageScope


async def build_condition_cards(db: AsyncSession, scope: PageScope) -> BuiltCards:
    return BuiltCards.empty()
