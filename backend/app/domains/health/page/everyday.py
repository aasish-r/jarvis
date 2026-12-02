"""Weight, Food, Sleep and Steps & workouts cards (#555 T2).

Contract: return ``BuiltCards`` for the owner; return ``BuiltCards.empty()`` for a
shared viewer (everyday cards are owner-only in loop 1). A card exists only when
its kind has data. Stub until T2 lands.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.health.page.contract import BuiltCards, PageScope


async def build_everyday_cards(db: AsyncSession, scope: PageScope) -> BuiltCards:
    return BuiltCards.empty()
