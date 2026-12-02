"""Turn the builders' cards into the Health page (#555 T4).

Contract owned here: apply the viewer's Pin/Hide (``placement``), decorate
goal-linked cards, order cards (pinned, goal-linked, needs attention, most recent
activity), cap Today at 4 and Needs attention at 3, set ``day_one`` and add the
prompts. The T1 version applies Pin/Hide and a provisional order; T4 completes it.
"""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.health.page.contract import (
    HealthPageResponse,
    HiddenCard,
    PageScope,
)
from app.domains.health.page.prompts import build_prompts
from app.domains.health.page.registry import CARD_BUILDERS


async def assemble_page(
    db: AsyncSession, scope: PageScope, placement: dict[str, list[str]]
) -> HealthPageResponse:
    pinned = set(placement.get("pinned", []))
    hidden_keys = set(placement.get("hidden", []))
    cards, today, attention, resolved = [], [], [], []
    for builder in CARD_BUILDERS:
        built = await builder(db, scope)
        cards += built.cards
        today += built.today
        attention += built.attention
        resolved += built.resolved

    hidden = [HiddenCard(key=c.key, title=c.title) for c in cards if c.key in hidden_keys]
    shown = [c for c in cards if c.key not in hidden_keys]
    for card in shown:
        card.pinned = card.key in pinned
    shown.sort(
        key=lambda c: (
            not c.pinned,
            not c.needs_attention,
            -(c.last_activity.toordinal() if c.last_activity else 0),
        )
    )
    prompts = await build_prompts(db, scope, shown) if scope.is_owner else []
    return HealthPageResponse(
        owner_id=scope.owner_id,
        is_owner=scope.is_owner,
        generated_at=datetime.now(UTC),
        needs_attention=attention[:3],
        today=today[:4],
        cards=shown,
        hidden=hidden,
        resolved=resolved,
        day_one=not cards and not resolved,
        prompts=prompts,
    )
