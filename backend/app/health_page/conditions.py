"""Condition and Cycle cards (#555 T3).

Contract: one card per open, unmerged health issue (key ``condition:<id>``),
resolved issues (id and title) in ``resolved``, and the Cycle card only when imported cycle
data exists and ``scope.period_visible``.

Everything here is derived on read from ``HealthIssue``, ``HealthOccurrence``,
``VisitBrief`` and ``MenstrualCycle``. Cards carry counts, dates and severity
only: never an episode's notes, attachments or ``source_*`` fields, so a shared
viewer's cards already hold exactly what the shared health responses keep. The
Cycle card is decided by imported data plus the period role, never by the
profile's sex field.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.health.access import resolve_health_profile
from app.domains.health.models import HealthIssue, HealthOccurrence, MenstrualCycle, VisitBrief
from app.health_page.contract import (
    CONDITION_PREFIX,
    CYCLE_KEY,
    AttentionRow,
    BuiltCards,
    CardChart,
    ChartPoint,
    FooterItem,
    HealthCard,
    PageScope,
    ResolvedCondition,
    TodayFigure,
)

WEEKS = 13
CYCLES_SHOWN = 6
#: A visit whose appointment is this many days away (or fewer) needs attention.
VISIT_SOON_DAYS = 7
#: Past this many days since the last imported period start, the import is stale:
#: say so rather than report a "day of cycle" nobody is living.
STALE_CYCLE_DAYS = 90


async def build_condition_cards(db: AsyncSession, scope: PageScope) -> BuiltCards:
    built = BuiltCards.empty()
    await _add_conditions(db, scope, built)
    if scope.period_visible:
        await _add_cycle(db, scope, built)
    return built


# --- Conditions -----------------------------------------------------------------


@dataclass
class _Episode:
    start: date
    severity: int | None


def _day(value: date) -> str:
    return f"{value:%b} {value.day}"


def _weekday(value: date) -> str:
    return f"{value:%a} {value:%b} {value.day}"


def _episodes(count: int) -> str:
    return f"{count} episode{'' if count == 1 else 's'}"


async def _can_open_briefs(db: AsyncSession, scope: PageScope) -> bool:
    """Visit briefs open only for roles the brief routes allow (owner or manager)."""
    if scope.is_owner:
        return True
    try:
        await resolve_health_profile(db, scope.viewer_id, scope.owner_id, "manage_briefs")
    except LookupError:
        return False
    return True


async def _add_conditions(db: AsyncSession, scope: PageScope, built: BuiltCards) -> None:
    issues = list(
        (
            await db.execute(
                select(HealthIssue).where(
                    HealthIssue.user_id == scope.owner_id, HealthIssue.deleted_at.is_(None)
                )
            )
        )
        .scalars()
        .all()
    )
    by_id = {issue.id: issue for issue in issues}

    def canonical(issue_id: str) -> str:
        seen: set[str] = set()
        while (merged := by_id[issue_id].merged_into_id) and issue_id not in seen:
            seen.add(issue_id)
            issue_id = merged
        return issue_id

    episodes: dict[str, list[_Episode]] = defaultdict(list)
    rows = await db.execute(
        select(
            HealthOccurrence.issue_id, HealthOccurrence.start_date, HealthOccurrence.severity
        ).where(
            HealthOccurrence.user_id == scope.owner_id,
            HealthOccurrence.start_date <= scope.today,
        )
    )
    for issue_id, start, severity in rows:
        if issue_id in by_id:
            episodes[canonical(issue_id)].append(_Episode(start, severity))

    live = [issue for issue in issues if issue.merged_into_id is None]
    resolved = sorted(
        (issue for issue in live if issue.status == "resolved"),
        key=lambda issue: (issue.resolved_at or date.min, issue.display_name),
        reverse=True,
    )
    built.resolved += [
        ResolvedCondition(id=issue.id, title=issue.display_name) for issue in resolved
    ]

    open_issues = [issue for issue in live if issue.status == "open" and episodes[issue.id]]
    briefs = await _briefs_by_issue(db, scope, canonical) if open_issues else {}
    for issue in sorted(open_issues, key=lambda issue: issue.display_name.casefold()):
        card, attention = _condition_card(scope, issue, episodes[issue.id], briefs.get(issue.id))
        built.cards.append(card)
        built.attention += attention


async def _briefs_by_issue(
    db: AsyncSession, scope: PageScope, canonical: Callable[[str], str]
) -> dict[str, VisitBrief]:
    """The brief to open from each condition card: the next upcoming appointment,
    otherwise the most recently written brief that covers the condition."""
    if not await _can_open_briefs(db, scope):
        return {}
    briefs = (
        (await db.execute(select(VisitBrief).where(VisitBrief.user_id == scope.owner_id)))
        .scalars()
        .all()
    )

    def rank(brief: VisitBrief) -> tuple[int, float]:
        appointment = brief.appointment_date
        if appointment is not None and appointment >= scope.today:
            return (0, appointment.toordinal())
        written = brief.created_at or datetime.min
        return (1, -(written - datetime.min).total_seconds())

    chosen: dict[str, VisitBrief] = {}
    for brief in briefs:
        for raw_id in brief.issue_ids or []:
            try:
                issue_id = canonical(raw_id)
            except KeyError:
                continue
            current = chosen.get(issue_id)
            if current is None or rank(brief) < rank(current):
                chosen[issue_id] = brief
    return chosen


def _condition_card(
    scope: PageScope, issue: HealthIssue, episodes: list[_Episode], brief: VisitBrief | None
) -> tuple[HealthCard, list[AttentionRow]]:
    this_monday = scope.today - timedelta(days=scope.today.weekday())
    first_monday = this_monday - timedelta(weeks=WEEKS - 1)
    counts = [0] * WEEKS
    window: list[_Episode] = []
    for episode in episodes:
        if episode.start >= first_monday:
            counts[(episode.start - first_monday).days // 7] += 1
            window.append(episode)
    this_week, last_week = counts[-1], counts[-2]
    latest = max(episode.start for episode in episodes)
    rising = this_week > last_week

    key = f"{CONDITION_PREFIX}{issue.id}"
    footer = [
        FooterItem(text=f"Last episode {_day(latest)}"),
        FooterItem(text="Episodes ▾", link=f"episodes:{issue.id}"),
    ]
    attention: list[AttentionRow] = []
    if rising:
        attention.append(
            AttentionRow(
                text=(
                    f"{issue.display_name}: {_episodes(this_week)} this week, {last_week} last week"
                ),
                card_key=key,
            )
        )
    if brief is not None:
        appointment = brief.appointment_date
        upcoming = appointment is not None and appointment >= scope.today
        footer.append(
            FooterItem(
                text=f"Visit brief · {_weekday(appointment)}" if upcoming else "Visit brief",
                link=f"visit_brief:{brief.id}",
            )
        )
        if upcoming and (appointment - scope.today).days <= VISIT_SOON_DAYS:
            attention.append(
                AttentionRow(
                    text=f"Visit for {issue.display_name} on {_weekday(appointment)}",
                    card_key=key,
                    brief_id=brief.id,
                )
            )

    card = HealthCard(
        key=key,
        kind="condition",
        title=issue.display_name,
        value=f"{this_week} this week" if this_week else "None this week",
        sentence=_condition_sentence(window, counts, latest),
        chart=CardChart(
            form="weekly_bars",
            range_label=f"{WEEKS} weeks",
            points=[
                ChartPoint(
                    x=(first_monday + timedelta(weeks=index)).isoformat(),
                    y=count,
                    highlight=index == WEEKS - 1,
                )
                for index, count in enumerate(counts)
            ],
            unit="episodes",
        ),
        footer=footer,
        empty_line=(
            "No episodes this week. Tell Jarvis if it flares up."
            if scope.is_owner and not this_week
            else None
        ),
        chip="Mind" if issue.domain == "mental" else "Body",
        needs_attention=rising or any(row.brief_id for row in attention),
        last_activity=latest,
    )
    return card, attention


def _condition_sentence(window: list[_Episode], counts: list[int], latest: date) -> str:
    total = sum(counts)
    if not total:
        return f"No episodes in {WEEKS} weeks; the last was on {_day(latest)}."
    this_week, last_week = counts[-1], counts[-2]
    if this_week > last_week:
        lead = f"{_episodes(this_week)} this week against {last_week} last week"
    else:
        recent, before = sum(counts[-4:]), sum(counts[-8:-4])
        lead = f"{_episodes(total)} in {WEEKS} weeks"
        if recent < before:
            lead += ", fewer in the last 4 weeks than the 4 before"
        elif recent > before:
            lead += ", more in the last 4 weeks than the 4 before"
    severities = [episode.severity for episode in window if episode.severity is not None]
    if not severities:
        return f"{lead}."
    typical = round(median(severities))
    worst = max(severities)
    if worst > typical:
        return f"{lead}; severity usually {typical} of 10, at worst {worst}."
    return f"{lead}; severity usually {typical} of 10."


# --- Cycle ----------------------------------------------------------------------


async def _add_cycle(db: AsyncSession, scope: PageScope, built: BuiltCards) -> None:
    starts = sorted(
        {
            start
            for start in (
                await db.execute(
                    select(MenstrualCycle.start_date).where(
                        MenstrualCycle.user_id == scope.owner_id,
                        MenstrualCycle.start_date <= scope.today,
                    )
                )
            ).scalars()
        }
    )
    if not starts:
        return
    last = starts[-1]
    pairs = list(zip(starts[:-1], starts[1:], strict=True))[-CYCLES_SHOWN:]
    lengths = [(later - earlier).days for earlier, later in pairs]
    day_of_cycle = (scope.today - last).days + 1
    stale = day_of_cycle > STALE_CYCLE_DAYS

    if stale:
        value = None
        sentence = (
            f"The last period Health Connect sent started on {_day(last)}; nothing newer yet."
        )
    elif not lengths:
        value = f"Day {day_of_cycle}"
        sentence = "One more period from Health Connect and Jarvis can estimate the next one."
    else:
        early = last + timedelta(days=min(lengths))
        late = last + timedelta(days=max(lengths))
        when = _day(early) if early == late else f"{_day(early)}–{_day(late)}"
        value = f"Day {day_of_cycle}"
        span = (
            f"{lengths[0]} days"
            if min(lengths) == max(lengths)
            else f"{min(lengths)}–{max(lengths)} days"
        )
        count = len(lengths)
        basis = f"your last {count} cycles" if count > 1 else "your last cycle"
        if late < scope.today:
            sentence = f"Later than {basis} ({span}); it was likely by {_day(late)}."
        else:
            sentence = f"Next period likely {when}, from {basis} ({span})."

    count = len(lengths)
    built.cards.append(
        HealthCard(
            key=CYCLE_KEY,
            kind="cycle",
            title="Cycle",
            value=value,
            sentence=sentence,
            chart=CardChart(
                form="cycle_lengths",
                range_label=f"Last {count} cycles" if count > 1 else "Last cycle",
                points=[
                    ChartPoint(x=earlier.isoformat(), y=length)
                    for (earlier, _), length in zip(pairs, lengths, strict=True)
                ],
                unit="days",
            ),
            footer=[FooterItem(text="From Health Connect")],
            last_activity=last,
        )
    )
    if value is not None:
        built.today.append(TodayFigure(text=f"Cycle day {day_of_cycle}", card_key=CYCLE_KEY))
