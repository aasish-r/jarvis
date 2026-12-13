"""Turn the builders' cards into the Health page (#555 T4).

Runs every builder in the registry, then:

- **Goals** (``page/goals.py``): an active goal with a ``measure`` decorates its
  card (target line, progress, pace, Habits) or adds the card when its data
  doesn't exist yet (AC20, AC23).
- **Needs attention** (max 3, AC9, AC22): a visit brief whose appointment is
  within 7 days; an active health goal behind pace; an open condition with more
  episodes this week than last week. A row's card is flagged ``needs_attention``.
  Rows whose card is hidden are dropped.
- **Pin/Hide** (AC7): hidden cards move to ``hidden[]``; pinned cards are flagged.
- **Order** (AC8, AC20): pinned, then goal-linked, then needs attention, then
  most recent activity.
- **Today** (max 4): goal-linked figures first.
- **Day one** (AC10): the owner has no health data at all, so the page shows
  only the day-one card (every other section is empty).
"""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.health.access import resolve_health_profile
from app.domains.health.models import VisitBrief
from app.health_page.contract import (
    CONDITION_PREFIX,
    AttentionRow,
    HealthCard,
    HealthPageResponse,
    HiddenCard,
    PageScope,
    ResolvedCondition,
    TodayFigure,
)
from app.health_page.goals import behind_rows, decorate_cards, health_goal_links
from app.health_page.prompts import build_prompts
from app.health_page.registry import CARD_BUILDERS

MAX_ATTENTION = 3
MAX_TODAY = 4
BRIEF_HORIZON_DAYS = 7


async def assemble_page(
    db: AsyncSession, scope: PageScope, placement: dict[str, list[str]]
) -> HealthPageResponse:
    pinned = set(placement.get("pinned", []))
    hidden_keys = set(placement.get("hidden", []))
    cards: list[HealthCard] = []
    today: list[TodayFigure] = []
    built_attention: list[AttentionRow] = []
    resolved: list[ResolvedCondition] = []
    for builder in CARD_BUILDERS:
        built = await builder(db, scope)
        cards += built.cards
        today += built.today
        built_attention += built.attention
        resolved += built.resolved

    links = await health_goal_links(db, scope)
    day_one = scope.is_owner and not cards and not resolved and not links
    if day_one:
        return HealthPageResponse(
            owner_id=scope.owner_id,
            is_owner=True,
            generated_at=datetime.now(UTC),
            day_one=True,
            prompts=await build_prompts(db, scope, []),
        )

    cards = decorate_cards(cards, links)
    goal_keys = {link.card_key for link in links}
    by_key = {card.key: card for card in cards}

    attention = _dedupe(built_attention + await _brief_rows(db, scope, by_key) + behind_rows(links))
    for row in attention:
        if row.card_key in by_key:
            by_key[row.card_key].needs_attention = True
    attention = [row for row in attention if row.card_key not in hidden_keys]

    hidden = [HiddenCard(key=c.key, title=c.title) for c in cards if c.key in hidden_keys]
    shown = [c for c in cards if c.key not in hidden_keys]
    for card in shown:
        card.pinned = card.key in pinned
    shown.sort(
        key=lambda c: (
            not c.pinned,
            c.key not in goal_keys,
            not c.needs_attention,
            -(c.last_activity.toordinal() if c.last_activity else 0),
        )
    )
    shown_keys = {card.key for card in shown}
    today = [fig for fig in today if fig.card_key is None or fig.card_key in shown_keys]
    today.sort(key=lambda fig: fig.card_key not in goal_keys)

    prompts = await build_prompts(db, scope, shown) if scope.is_owner else []
    return HealthPageResponse(
        owner_id=scope.owner_id,
        is_owner=scope.is_owner,
        generated_at=datetime.now(UTC),
        needs_attention=attention[:MAX_ATTENTION],
        today=today[:MAX_TODAY],
        cards=shown,
        hidden=hidden,
        resolved=resolved,
        day_one=False,
        prompts=prompts,
    )


def _dedupe(rows: list[AttentionRow]) -> list[AttentionRow]:
    # One row per visit brief, whichever builder raised it first (the conditions
    # builder's row links its card); otherwise one row per card.
    seen: set[tuple[str, str | None]] = set()
    out: list[AttentionRow] = []
    for row in rows:
        key = ("brief", row.brief_id) if row.brief_id else ("card", row.card_key)
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def _day_label(day: date, today: date) -> str:
    if day == today:
        return "today"
    if day == today + timedelta(days=1):
        return "tomorrow"
    return f"{day.strftime('%a %b')} {day.day}"


async def _brief_rows(
    db: AsyncSession, scope: PageScope, by_key: dict[str, HealthCard]
) -> list[AttentionRow]:
    """A visit brief whose appointment is within the next 7 days (AC9).

    Only for a viewer who may open briefs (the owner, or a grant that manages
    them). The conditions the brief covers are flagged as needing attention.
    """
    try:
        await resolve_health_profile(db, scope.viewer_id, scope.owner_id, "manage_briefs")
    except LookupError:
        return []
    briefs = (
        (
            await db.execute(
                select(VisitBrief)
                .where(
                    VisitBrief.user_id == scope.owner_id,
                    VisitBrief.appointment_date.is_not(None),
                    VisitBrief.appointment_date >= scope.today,
                    VisitBrief.appointment_date <= scope.today + timedelta(days=BRIEF_HORIZON_DAYS),
                )
                .order_by(VisitBrief.appointment_date.asc())
            )
        )
        .scalars()
        .all()
    )
    rows: list[AttentionRow] = []
    for brief in briefs:
        when = _day_label(brief.appointment_date, scope.today)
        title = brief.title or "Visit"
        rows.append(AttentionRow(text=f"{title} {when}: brief ready", brief_id=brief.id))
        for issue_id in brief.issue_ids or []:
            card = by_key.get(f"{CONDITION_PREFIX}{issue_id}")
            if card is not None:
                card.needs_attention = True
    return rows
