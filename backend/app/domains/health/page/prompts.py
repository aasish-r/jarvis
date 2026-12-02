"""Health prompts and tips above the composer (#555 T5).

Contract: at most three ``HealthPrompt`` for the owner (never for a shared
viewer), at most one of them a tip. A tip is never offered on two visits in a
row (``settings.health_page["tips"]`` holds each tip's last shown date) and
retires once its capability has been used. ``built`` is the page's cards, so a
prompt can follow what the page shows. Stub until T5 lands.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.health.page.contract import HealthCard, HealthPrompt, PageScope


async def build_prompts(
    db: AsyncSession, scope: PageScope, cards: list[HealthCard]
) -> list[HealthPrompt]:
    return []
