"""The pause's "why" themes (#557): reading them for the page and consolidating them.

A theme is not a table: it is the distinct ``theme`` label on ``FocusPause`` rows,
kept in the owner's own phrasing (mental README, "Theme storage").

- ``read_theme_summary`` counts how pauses ended in a period and, once at least
  ``MIN_ANSWERS`` answers exist, groups them by theme with a count, one verbatim
  example quote, the theme's coaching reason and, for the most common themes, one
  idea with an action.
- ``recent_theme_labels`` lists the owner's labels by use: the pause context's
  shortcuts and the labels the reply may join.
- ``consolidate_user_themes`` folds near-duplicate labels into one of the owner's
  own labels: first deterministically (case, spacing and end punctuation), then
  with one model call over the remaining labels. The scheduled job in
  ``app.core.scheduler`` runs it for every owner with themed answers.
"""

from __future__ import annotations

import logging
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.focus_pause import consolidate_theme_labels, normalise_label
from app.ai.llm import LLMClient, get_llm_client
from app.config import settings
from app.core.cross_domain_reads import source_label
from app.core.time import local_day_window_utc, to_local, user_tz
from app.domains.mental.models import FocusPause
from app.domains.mental.schemas import (
    FocusDayPause,
    FocusPauseCounts,
    FocusTheme,
    FocusThemeIdea,
    FocusWhy,
)
from app.domains.wellbeing.models import WellbeingTrackedDomain

logger = logging.getLogger(__name__)

#: Below this many answers in the period the page shows a quiet empty state (AC12).
MIN_ANSWERS = 10
#: How many of the most common themes carry an idea.
IDEA_THEMES = 3
#: A theme needs this many answers before it carries an idea.
IDEA_MIN_COUNT = 2
#: How far back the consolidation job looks for labels.
CONSOLIDATE_LOOKBACK_DAYS = 90
#: Most labels handed to the model in one consolidation call.
CONSOLIDATE_MAX_LABELS = 60
#: The model step runs only when a themed answer arrived this recently (the job is
#: daily, so an owner with no new answers costs no model call).
CONSOLIDATE_FRESH_HOURS = 26

#: Words in a theme's answers that say the site or app was needed for the work.
_WORK_NEED_WORDS = (
    "for work",
    "needed it",
    "need it for",
    "needed for",
    "look up",
    "looking up",
    "looked up",
    "research",
    "reference",
    "docs",
    "documentation",
    "check a message",
    "work chat",
    "colleague",
)


def _naive_utc(instant: datetime) -> datetime:
    """Stored instants are naive UTC; compare like with like."""
    if instant.tzinfo is not None:
        instant = instant.astimezone(UTC).replace(tzinfo=None)
    return instant


async def _period_bounds(
    db: AsyncSession, user_id: str, start: date, end: date
) -> tuple[datetime, datetime]:
    tz = await user_tz(db, user_id)
    first, _ = local_day_window_utc(tz, start)
    _, last = local_day_window_utc(tz, end)
    return first, last


async def recent_theme_labels(
    db: AsyncSession, user_id: str, since: datetime, limit: int
) -> list[str]:
    """The owner's theme labels since ``since``, most used first (then most recent)."""
    rows = await db.execute(
        select(
            FocusPause.theme,
            func.count(FocusPause.id).label("uses"),
            func.max(FocusPause.occurred_at).label("latest"),
        )
        .where(
            FocusPause.user_id == user_id,
            FocusPause.outcome == "answered",
            FocusPause.theme.is_not(None),
            FocusPause.occurred_at >= _naive_utc(since),
        )
        .group_by(FocusPause.theme)
        .order_by(func.count(FocusPause.id).desc(), func.max(FocusPause.occurred_at).desc())
        .limit(limit)
    )
    return [theme for theme, _uses, _latest in rows.all() if theme]


def _example_quote(theme: str, answers: list[FocusPause]) -> str:
    """One answer verbatim: the latest typed one, else the latest at all."""
    key = normalise_label(theme)
    typed = [row for row in answers if row.answer and normalise_label(row.answer) != key]
    pick = (typed or answers)[0]
    return (pick.answer or theme).strip()


def _work_item(
    answers: list[FocusPause], tracked: dict[tuple[str, str], WellbeingTrackedDomain]
) -> WellbeingTrackedDomain | None:
    """The tracked item a "needed it for work" theme points at, when it is clear.

    The theme's answers must say the site or app was needed for the work, and most
    of its pauses must have hit one tracked item that is not already work.
    """
    text = " ".join((row.answer or "") for row in answers).casefold()
    if not any(word in text for word in _WORK_NEED_WORDS):
        return None
    hits: Counter[tuple[str, str]] = Counter()
    for row in answers:
        if row.domain:
            hits[("web", row.domain.lower())] += 1
        elif row.app_package:
            hits[("android", row.app_package.lower())] += 1
    if not hits:
        return None
    key, count = hits.most_common(1)[0]
    item = tracked.get(key)
    if item is None or item.category == "professional" or count * 2 < len(answers):
        return None
    return item


def _idea(
    theme: str,
    reason: str | None,
    answers: list[FocusPause],
    tracked: dict[tuple[str, str], WellbeingTrackedDomain],
) -> FocusThemeIdea:
    """One matching idea with an action for a common theme (AC12)."""
    work = _work_item(answers, tracked)
    if work is not None:
        label = source_label({"domain": work.domain, "app_package": work.app_package})
        return FocusThemeIdea(
            text=f"If you need {label} for the work, mark it as work so it stops pausing.",
            action="mark_as_work",
            tracked_item_id=work.id,
        )
    if reason in {"unclear", "too-hard"}:
        return FocusThemeIdea(
            text="Before each block, write the first small step on the task.",
            action="make_change",
        )
    if reason == "capacity":
        return FocusThemeIdea(
            text="Put a short break before your hardest block, and keep that block short.",
            action="make_change",
        )
    if reason in {"no-cue", "avoidance"}:
        return FocusThemeIdea(
            text="Put the phone out of reach for the first ten minutes of each block.",
            action="make_change",
        )
    return FocusThemeIdea(
        text=f"Talk through “{theme}” with Jarvis and find one thing to try.",
        action="ask_jarvis",
    )


async def read_day_pauses(
    db: AsyncSession, user_id: str, day: date
) -> tuple[list[FocusDayPause], FocusPauseCounts]:
    """The pauses shown on one local day, earliest first, with how they ended."""
    tz = await user_tz(db, user_id)
    first, last = await _period_bounds(db, user_id, day, day)
    rows = (
        (
            await db.execute(
                select(FocusPause)
                .where(
                    FocusPause.user_id == user_id,
                    FocusPause.occurred_at >= first,
                    FocusPause.occurred_at < last,
                )
                .order_by(FocusPause.occurred_at.asc(), FocusPause.id.asc())
            )
        )
        .scalars()
        .all()
    )
    pauses = [
        FocusDayPause(
            id=row.id,
            time=to_local(row.occurred_at.replace(tzinfo=UTC), tz).strftime("%H:%M"),
            label=source_label({"domain": row.domain, "app_package": row.app_package}),
            outcome=row.outcome,  # type: ignore[arg-type]
            answer=row.answer,
        )
        for row in rows
    ]
    outcomes = Counter(row.outcome for row in rows)
    counts = FocusPauseCounts(
        total=len(rows),
        back=outcomes.get("back", 0),
        skip=outcomes.get("skip", 0),
        answered=outcomes.get("answered", 0),
    )
    return pauses, counts


async def read_theme_summary(db: AsyncSession, user_id: str, start: date, end: date) -> FocusWhy:
    """The "why" card for the local days ``start``..``end`` (AC11, AC12)."""
    first, last = await _period_bounds(db, user_id, start, end)
    rows = (
        (
            await db.execute(
                select(FocusPause)
                .where(
                    FocusPause.user_id == user_id,
                    FocusPause.occurred_at >= first,
                    FocusPause.occurred_at < last,
                )
                .order_by(FocusPause.occurred_at.desc(), FocusPause.id.desc())
            )
        )
        .scalars()
        .all()
    )
    outcomes = Counter(row.outcome for row in rows)
    counts = FocusPauseCounts(
        total=len(rows),
        back=outcomes.get("back", 0),
        skip=outcomes.get("skip", 0),
        answered=outcomes.get("answered", 0),
    )
    answers = [row for row in rows if row.outcome == "answered"]
    why = FocusWhy(answer_count=len(answers), min_answers=MIN_ANSWERS, pauses=counts)
    if len(answers) < MIN_ANSWERS:
        return why

    by_theme: dict[str, list[FocusPause]] = defaultdict(list)
    for row in answers:
        if row.theme:
            by_theme[row.theme].append(row)
    # Most answers first; ties go to the theme answered most recently.
    ordered = sorted(
        by_theme.items(), key=lambda item: (-len(item[1]), -item[1][0].occurred_at.timestamp())
    )
    tracked_rows = (
        (
            await db.execute(
                select(WellbeingTrackedDomain).where(WellbeingTrackedDomain.user_id == user_id)
            )
        )
        .scalars()
        .all()
    )
    tracked = {
        (row.kind, (row.domain or row.app_package or "").lower()): row for row in tracked_rows
    }
    themes: list[FocusTheme] = []
    for index, (label, members) in enumerate(ordered):
        reasons = Counter(row.reason for row in members if row.reason)
        reason = reasons.most_common(1)[0][0] if reasons else None
        idea = (
            _idea(label, reason, members, tracked)
            if index < IDEA_THEMES and len(members) >= IDEA_MIN_COUNT
            else None
        )
        themes.append(
            FocusTheme(
                label=label,
                count=len(members),
                example_quote=_example_quote(label, members),
                reason=reason,
                idea=idea,
            )
        )
    why.themes = themes
    return why


# --- consolidation -----------------------------------------------------------------


async def _rename(db: AsyncSession, user_id: str, old: str, new: str) -> int:
    result = await db.execute(
        update(FocusPause)
        .where(FocusPause.user_id == user_id, FocusPause.theme == old)
        .values(theme=new)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount or 0


async def consolidate_user_themes(
    db: AsyncSession, user_id: str, *, llm: LLMClient | None = None, now: datetime | None = None
) -> int:
    """Fold one owner's near-duplicate theme labels; returns the rows relabelled.

    Exact duplicates (case, spacing, end punctuation) merge without a model, into
    the spelling used most. When a themed answer arrived in the last
    ``CONSOLIDATE_FRESH_HOURS``, the remaining labels go to the model once; it may
    only keep one of the owner's labels per group, never coin one. A model failure
    leaves the deterministic merges in place.
    """
    instant = now or datetime.now(UTC)
    since = _naive_utc(instant - timedelta(days=CONSOLIDATE_LOOKBACK_DAYS))
    rows = await db.execute(
        select(FocusPause.theme, func.count(FocusPause.id))
        .where(
            FocusPause.user_id == user_id,
            FocusPause.theme.is_not(None),
            FocusPause.occurred_at >= since,
        )
        .group_by(FocusPause.theme)
    )
    counts = {theme: count for theme, count in rows.all() if theme}
    relabelled = 0

    groups: dict[str, list[str]] = defaultdict(list)
    for label in counts:
        groups[normalise_label(label)].append(label)
    for spellings in groups.values():
        if len(spellings) < 2:
            continue
        keep = max(spellings, key=lambda label: (counts[label], label))
        for label in spellings:
            if label != keep:
                relabelled += await _rename(db, user_id, label, keep)
                counts[keep] += counts.pop(label)

    fresh = (
        await db.execute(
            select(func.count(FocusPause.id)).where(
                FocusPause.user_id == user_id,
                FocusPause.theme.is_not(None),
                FocusPause.occurred_at
                >= _naive_utc(instant - timedelta(hours=CONSOLIDATE_FRESH_HOURS)),
            )
        )
    ).scalar_one()
    if fresh and len(counts) >= 2:
        labels = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[
            :CONSOLIDATE_MAX_LABELS
        ]
        client = llm or get_llm_client(settings.simple_model)
        try:
            merges = await consolidate_theme_labels(client, labels)
        except Exception:
            logger.exception("Focus theme consolidation model call failed user=%s", user_id)
        else:
            for merge in merges.merges:
                for label in merge.absorb:
                    relabelled += await _rename(db, user_id, label, merge.keep)
    if relabelled:
        logger.info("Focus themes consolidated user=%s rows=%d", user_id, relabelled)
    return relabelled


async def users_with_themes(db: AsyncSession, *, now: datetime | None = None) -> list[str]:
    """Owners with themed answers inside the consolidation lookback."""
    instant = now or datetime.now(UTC)
    since = _naive_utc(instant - timedelta(days=CONSOLIDATE_LOOKBACK_DAYS))
    rows = await db.execute(
        select(FocusPause.user_id)
        .where(FocusPause.theme.is_not(None), FocusPause.occurred_at >= since)
        .distinct()
    )
    return [user_id for (user_id,) in rows.all()]
