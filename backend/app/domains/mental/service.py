import re
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cross_domain_reads import YOUTUBE_ANDROID, YOUTUBE_WEB, source_label
from app.core.time import day_bounds, to_local, user_tz
from app.domains.memory.models import Memory
from app.domains.memory.service import list_memories
from app.domains.mental.reality_overlay import load_focus_facts
from app.domains.mental.schemas import (
    FocusFollowThrough,
    FocusPlanVsReality,
    FocusRupture,
    FocusTrend,
    FocusTrendDay,
)
from app.domains.planner.models import TimeBlock
from app.domains.planner.service import list_slots_for_day
from app.domains.wellbeing.models import WellbeingDailyRollup
from app.domains.wellbeing.service import planner_day_wellbeing
from app.domains.wellbeing.service import summary as wellbeing_summary

TREND_BLOCK_TYPES = {"focus"}

_FOCUS_TARGET_RE = re.compile(
    r"(?=.*\b(?:focus(?:ed)?|deep work)\b)"
    r".*?\b(?P<amount>\d+)\s*(?P<unit>h(?:ours?)?|m(?:in(?:ute)?s?)?)\b",
    re.IGNORECASE,
)


def _minutes(seconds: int) -> int:
    return int(round(seconds / 60))


def parse_daily_focus_target(text: str) -> int | None:
    match = _FOCUS_TARGET_RE.search(text)
    if match is None:
        return None
    amount = int(match["amount"])
    return amount * 60 if match["unit"].lower().startswith("h") else amount


def _source_bucket_key(item: dict) -> str:
    domain = str(item.get("domain") or "").lower()
    package = str(item.get("app_package") or "").lower()
    if domain == YOUTUBE_WEB or package == YOUTUBE_ANDROID:
        return "youtube"
    if domain:
        return f"domain:{domain}"
    if package:
        return f"app:{package}"
    return "unknown"


async def _focus_day_data(db: AsyncSession, user_id: str, day: date) -> tuple[list, dict]:
    slots = [
        slot
        for slot in await list_slots_for_day(db, user_id, day)
        if slot.block_type == "focus" and slot.ends_at is not None
    ]
    focus_windows = [(slot.starts_at, slot.ends_at) for slot in slots]
    wb = await wellbeing_summary(db, user_id, day, day, focus_blocks=focus_windows)
    return slots, wb


def _focus_summary_from_data(slots: list, wb: dict) -> dict:
    compliance = wb.get("focus_block_compliance", [])
    blocks: list[dict] = []
    planned_total = 0
    slipped_total = 0
    opens_total = 0
    distraction_seconds = 0
    for slot, comp in zip(slots, compliance, strict=False):
        planned_total += max(0, int((slot.ends_at - slot.starts_at).total_seconds() // 60))
        seconds = int(comp.get("distraction_seconds", 0))
        slipped_total += _minutes(seconds)
        opens_total += int(comp.get("opens_during_block", 0))
        distraction_seconds += seconds
        blocks.append(
            {
                "status": "distracted" if seconds else "clean",
                "distraction_minutes": _minutes(seconds),
            }
        )

    return {
        "required_focus_minutes": None,
        "today_focus_minutes": max(0, planned_total - slipped_total),
        "in_block_distraction_minutes": _minutes(distraction_seconds),
        "in_block_distraction_opens": opens_total,
        "blocks": blocks,
    }


async def get_focus_summary(db: AsyncSession, user_id: str, day: date) -> dict:
    slots, wb = await _focus_day_data(db, user_id, day)
    summary = _focus_summary_from_data(slots, wb)
    summary["required_focus_minutes"], _ = await list_focus_rule_evidence(
        db, user_id, day, summary["today_focus_minutes"]
    )
    return summary


def _rule_applies_on(schedule: dict | None, weekday: int) -> bool:
    """A rule applies on ``weekday`` (Mon=0) when its schedule lists it; none means every day."""
    weekdays = schedule.get("weekdays") if isinstance(schedule, dict) else None
    if not weekdays:
        return True
    try:
        return weekday in {int(day) for day in weekdays}
    except (TypeError, ValueError):
        return True


def focus_rules(memories: list[Memory]) -> list[tuple[Memory, int]]:
    """Active rule memories about how the owner plans that state a daily focus target.

    Only Planning rules (or ones the owner put Everywhere) count; a Money or Health
    rule never sets a focus target. Each is paired with its target in minutes.
    """
    return [
        (memory, target)
        for memory in memories
        if memory.status == "active"
        and memory.kind == "rule"
        and memory.domain in ("planning", "everywhere")
        and (target := parse_daily_focus_target(memory.text)) is not None
    ]


def focus_target_on(rules: list[tuple[Memory, int]], day: date) -> int | None:
    """The day's target: the highest among the rules that apply that weekday."""
    return max(
        (target for memory, target in rules if _rule_applies_on(memory.schedule, day.weekday())),
        default=None,
    )


async def list_focus_rule_evidence(
    db: AsyncSession, user_id: str, day: date, actual_minutes: int
) -> tuple[int | None, list[dict]]:
    """The day's focus target and rule evidence, read from active rule memories.

    Only rules about how the owner plans count (Planning, or Everywhere when they put
    one there); a Money or Health rule never sets a focus target.
    """
    rules = [
        memory
        for memory in await list_memories(db, user_id, status="active")
        if memory.kind == "rule"
        and memory.domain in ("planning", "everywhere")
        and _rule_applies_on(memory.schedule, day.weekday())
    ]
    targets = [
        target for rule in rules if (target := parse_daily_focus_target(rule.text)) is not None
    ]
    evidence: list[dict] = []
    for rule in rules:
        target = parse_daily_focus_target(rule.text)
        status = "awaiting_evidence"
        detail = "Awaiting evidence"
        if target is not None:
            remaining = max(0, target - actual_minutes)
            status = "on_track" if remaining == 0 else "behind"
            detail = "Target met" if remaining == 0 else f"{remaining}m remaining"
        evidence.append({"id": rule.id, "text": rule.text, "status": status, "detail": detail})
    return max(targets, default=None), evidence


async def get_focus_dashboard(db: AsyncSession, user_id: str, day: date) -> dict:
    tz = await user_tz(db, user_id)
    slots, wb = await _focus_day_data(db, user_id, day)
    focus_summary = _focus_summary_from_data(slots, wb)
    compliance = wb.get("focus_block_compliance", [])

    blocks: list[dict] = []
    planned_total = 0
    opens_total = 0
    for slot, comp in zip(slots, compliance, strict=False):
        planned = max(0, int((slot.ends_at - slot.starts_at).total_seconds() // 60))
        slipped = _minutes(int(comp.get("distraction_seconds", 0)))
        opens = int(comp.get("opens_during_block", 0))
        planned_total += planned
        opens_total += opens
        blocks.append(
            {
                "id": slot.id,
                # Stored block times are UTC; the dashboard renders local clock time.
                "start_time": to_local(slot.starts_at, tz).strftime("%H:%M"),
                "end_time": to_local(slot.ends_at, tz).strftime("%H:%M"),
                "title": slot.title,
                "planned_minutes": planned,
                "focused_minutes": max(0, planned - slipped),
                "slipped_minutes": slipped,
                "opens": opens,
                "top_distraction": comp.get("top_domain"),
            }
        )

    top_distractions_by_key: dict[str, dict] = {}
    for item in wb.get("by_domain", []):
        key = _source_bucket_key(item)
        bucket = top_distractions_by_key.setdefault(
            key,
            {
                "label": source_label(item),
                "opens": 0,
                "active_minutes": 0,
            },
        )
        bucket["opens"] += int(item.get("opens", 0))
        bucket["active_minutes"] += _minutes(int(item.get("active_seconds", 0)))

    context = (
        "during planned focus"
        if focus_summary["in_block_distraction_minutes"] > 0
        else "outside planned focus"
    )
    top_distractions = [
        {**item, "context": context}
        for item in sorted(
            top_distractions_by_key.values(),
            key=lambda bucket: bucket["active_minutes"],
            reverse=True,
        )[:5]
    ]

    return {
        "date": day,
        "stats": {
            "planned_focus_minutes": planned_total,
            "actual_focus_minutes": focus_summary["today_focus_minutes"],
            "distraction_opens": opens_total or int(wb.get("totals", {}).get("opens", 0)),
            "slipped_minutes": focus_summary["in_block_distraction_minutes"],
        },
        "blocks": blocks,
        "top_distractions": top_distractions,
    }


async def compute_follow_through(
    db: AsyncSession, user_id: str, start: date, end: date
) -> FocusFollowThrough:
    # Window dates are user-local; map them to UTC instants before querying.
    start_utc, _ = await day_bounds(db, user_id, start)
    _, end_utc = await day_bounds(db, user_id, end)
    rows = await db.execute(
        select(TimeBlock.status, func.count())
        .where(
            TimeBlock.user_id == user_id,
            TimeBlock.block_type.in_(TREND_BLOCK_TYPES),
            TimeBlock.starts_at >= start_utc,
            TimeBlock.starts_at < end_utc,
            TimeBlock.status.in_(["done", "cancelled"]),
        )
        .group_by(TimeBlock.status)
    )
    counts = {status: count for status, count in rows.all()}
    done = int(counts.get("done", 0))
    dropped = int(counts.get("cancelled", 0))
    total = done + dropped
    return FocusFollowThrough(done=done, dropped=dropped, rate=(done / total) if total else 0.0)


async def compute_trend(
    db: AsyncSession, user_id: str, start: date, end: date, *, now: datetime | None = None
) -> FocusTrend:
    """The focus trend over the local days ``start``..``end``.

    One batched read for the whole run (blocks and check-ins, wellbeing events,
    daily rollups, rule memories): the cost does not grow with the number of days.
    Distraction is tracked-app use *inside a focus block*; ``day_distraction_minutes``
    is the day's whole tracked time and is reported beside it, not called distraction.
    """
    facts = await load_focus_facts(db, user_id, start, end, now=now)
    tz = await user_tz(db, user_id)
    rules = focus_rules(await list_memories(db, user_id, status="active"))
    follow_through = await compute_follow_through(db, user_id, start, end)

    rollup_rows = await db.execute(
        select(WellbeingDailyRollup).where(
            WellbeingDailyRollup.user_id == user_id,
            WellbeingDailyRollup.date >= start,
            WellbeingDailyRollup.date <= end,
        )
    )
    day_seconds: dict[date, int] = defaultdict(int)
    opens_by_source: dict[tuple, int] = defaultdict(int)
    for rollup in rollup_rows.scalars().all():
        day_seconds[rollup.date] += rollup.active_seconds
        opens_by_source[(rollup.platform, rollup.domain, rollup.app_package)] += rollup.opens_count
    top_ruptures = [
        FocusRupture(label=domain or package or "Unknown", opens=opens)
        for (_, domain, package), opens in sorted(
            opens_by_source.items(), key=lambda item: item[1], reverse=True
        )[:3]
        if opens > 0
    ]

    planned: dict[date, int] = defaultdict(int)
    focused: dict[date, int] = defaultdict(int)
    in_block_minutes: dict[date, int] = defaultdict(int)
    in_block_opens: dict[date, int] = defaultdict(int)
    ratings: dict[date, tuple[list[int], list[int]]] = {}
    for block in facts.blocks:
        local_day = to_local(block.start, tz).date()
        if block.status != "cancelled":
            planned[local_day] += block.planned_minutes
        if block.counts:
            focused[local_day] += block.focused_minutes
            in_block_minutes[local_day] += _minutes(block.distraction_seconds)
            in_block_opens[local_day] += len(block.opens)
        if block.focus_rating is not None and block.work_rating is not None:
            focus_list, work_list = ratings.setdefault(local_day, ([], []))
            focus_list.append(block.focus_rating)
            work_list.append(block.work_rating)
    day_ratings = {
        day: (sum(focus) / len(focus), sum(work) / len(work))
        for day, (focus, work) in ratings.items()
    }
    quality_values = [quality for quality, _ in day_ratings.values()]
    baseline = (sum(quality_values) / len(quality_values)) if quality_values else None

    days: list[FocusTrendDay] = []
    planned_total = 0
    focused_total = 0
    tracked_days = 0
    current = start
    while current <= end:
        focus_quality, work_quality = day_ratings.get(current, (None, None))
        day_minutes = int(day_seconds.get(current, 0) / 60)
        planned_total += planned[current]
        focused_total += focused[current]
        if planned[current] or focused[current] or day_minutes or in_block_minutes[current]:
            tracked_days += 1
        days.append(
            FocusTrendDay(
                day=current.isoformat(),
                focus_quality=focus_quality,
                work_quality=work_quality,
                planned_min=planned[current],
                focused_min=focused[current],
                opens=in_block_opens[current],
                below_baseline=bool(
                    baseline is not None and focus_quality is not None and focus_quality < baseline
                ),
                required_focus_minutes=focus_target_on(rules, current),
                in_block_distraction_minutes=in_block_minutes[current],
                day_distraction_minutes=day_minutes,
            )
        )
        current += timedelta(days=1)

    note = None
    if planned_total and focused_total < planned_total:
        note = f"{planned_total - focused_total} minutes slipped from plan."

    return FocusTrend(
        days=days,
        follow_through=follow_through,
        top_ruptures=top_ruptures,
        plan_vs_reality=FocusPlanVsReality(
            planned_min=planned_total,
            focused_min=focused_total,
            note=note,
        ),
        has_history=tracked_days >= 2,
    )


async def get_focus_overview(db: AsyncSession, user_id: str, day: date, *, weeks: int = 2) -> dict:
    focus_summary = await get_focus_summary(db, user_id, day)
    _, rules = await list_focus_rule_evidence(
        db, user_id, day, focus_summary["today_focus_minutes"]
    )
    slots, _ = await _focus_day_data(db, user_id, day)
    focus_windows = [(slot.starts_at, slot.ends_at) for slot in slots]
    day_wellbeing = await wellbeing_summary(db, user_id, day, day, focus_blocks=focus_windows)
    anonymous = await planner_day_wellbeing(db, user_id, day, focus_blocks=focus_windows)
    sources: dict[str, dict] = {}
    for item in day_wellbeing.get("by_domain", []):
        key = _source_bucket_key(item)
        source = sources.setdefault(
            key, {"label": source_label(item), "opens": 0, "active_minutes": 0}
        )
        source["opens"] += int(item.get("opens", 0))
        source["active_minutes"] += _minutes(int(item.get("active_seconds", 0)))
    trend_start = day - timedelta(days=(weeks * 7) - 1)
    trend = await compute_trend(db, user_id, trend_start, day)
    return {
        "date": day,
        "focus_summary": focus_summary,
        "day_distractions": {
            "minutes": int(day_wellbeing.get("totals", {}).get("active_seconds", 0) / 60),
            "opens": int(day_wellbeing.get("totals", {}).get("opens", 0)),
            "sources": sorted(
                sources.values(), key=lambda item: item["active_minutes"], reverse=True
            ),
            "segments": anonymous.get("segments", []),
            "by_hour": day_wellbeing.get("by_hour", []),
        },
        "rules": rules,
        "progress": trend.model_dump(),
    }
