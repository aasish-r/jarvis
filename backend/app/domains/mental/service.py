import re
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cross_domain_reads import YOUTUBE_ANDROID, YOUTUBE_WEB, source_label
from app.core.effects import EffectResource, write_effect
from app.core.models import InputSource
from app.core.owner_scoped import OwnerScopedResource
from app.core.time import day_bounds, to_local, today, user_tz
from app.domains.guidelines.service import list_guidelines
from app.domains.mental.models import MentalFitnessLog, MentalFocusHabit, MentalFocusHabitCompletion
from app.domains.mental.schemas import (
    FocusFollowThrough,
    FocusPlanVsReality,
    FocusRupture,
    FocusTrend,
    FocusTrendDay,
)
from app.domains.planner.models import SessionFeedback, TimeBlock
from app.domains.planner.service import list_slots_for_day
from app.domains.wellbeing.service import planner_day_wellbeing
from app.domains.wellbeing.service import summary as wellbeing_summary

_mental_logs = OwnerScopedResource(MentalFitnessLog, label="Mental fitness log")

RECENT_MENTAL_STATUSES = frozenset({"confirmed", "pending_review"})

TREND_BLOCK_TYPES = {"focus", "task"}

DEFAULT_FOCUS_HABITS = [
    ("Phone away", ["phone away", "kept my phone away"]),
    ("10m meditation", ["meditated", "meditation"]),
    ("Site blocker on", ["site blocker", "blocker on"]),
]

_INTENT_MARKERS = (
    "should ",
    "need to ",
    "tomorrow",
    "will ",
    "want to ",
    "planning to ",
)

_FOCUS_TARGET_RE = re.compile(
    r"(?=.*\b(?:focus(?:ed)?|deep work)\b)"
    r".*?\b(?P<amount>\d+)\s*(?P<unit>h(?:ours?)?|m(?:in(?:ute)?s?)?)\b",
    re.IGNORECASE,
)


def _clean_keywords(value: list[str] | None) -> list[str] | None:
    if value is None:
        return None
    cleaned = [v.strip().lower() for v in value if v and v.strip()]
    return cleaned or None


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


def _sentences(text: str) -> list[str]:
    return [s.strip(" .!?") for s in re.split(r"[.!?\n]+", text) if s.strip()]


def _evidence_snippet(sentence: str) -> str:
    lowered = sentence.lower()
    for marker in (" and ", " but ", " then ", " so "):
        idx = lowered.find(marker)
        if idx > 0:
            return sentence[:idx].strip()
    return sentence[:200]


def _completed_evidence(text: str, keyword: str) -> str | None:
    key = keyword.lower().strip()
    for sentence in _sentences(text):
        lowered = sentence.lower()
        if key not in lowered:
            continue
        if any(marker in lowered for marker in _INTENT_MARKERS):
            continue
        if re.search(r"\b(i|we)\s+\w*ed\b", lowered) or "kept " in lowered or "used " in lowered:
            return _evidence_snippet(sentence)
    return None


async def ensure_default_focus_habits(db: AsyncSession, user_id: str) -> None:
    result = await db.execute(
        select(MentalFocusHabit.id).where(MentalFocusHabit.user_id == user_id).limit(1)
    )
    if result.scalar_one_or_none():
        return
    for rank, (title, keywords) in enumerate(DEFAULT_FOCUS_HABITS):
        db.add(
            MentalFocusHabit(
                user_id=user_id,
                title=title,
                match_keywords=keywords,
                active=True,
                sort_rank=rank,
            )
        )
    await db.flush()


async def list_focus_habits(db: AsyncSession, user_id: str) -> list[MentalFocusHabit]:
    await ensure_default_focus_habits(db, user_id)
    result = await db.execute(
        select(MentalFocusHabit)
        .where(MentalFocusHabit.user_id == user_id)
        .order_by(MentalFocusHabit.sort_rank, MentalFocusHabit.created_at)
    )
    return list(result.scalars().all())


async def get_focus_habit(db: AsyncSession, user_id: str, habit_id: str) -> MentalFocusHabit | None:
    result = await db.execute(
        select(MentalFocusHabit).where(
            MentalFocusHabit.id == habit_id,
            MentalFocusHabit.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def create_focus_habit(db: AsyncSession, user_id: str, data: dict) -> MentalFocusHabit:
    sort_rank = data.get("sort_rank")
    if sort_rank is None:
        result = await db.execute(
            select(func.coalesce(func.max(MentalFocusHabit.sort_rank), -1) + 1).where(
                MentalFocusHabit.user_id == user_id
            )
        )
        sort_rank = int(result.scalar_one())
    habit = MentalFocusHabit(
        user_id=user_id,
        title=data["title"].strip(),
        match_keywords=_clean_keywords(data.get("match_keywords")),
        active=data.get("active", True),
        sort_rank=sort_rank,
    )
    db.add(habit)
    await db.flush()
    await db.refresh(habit)
    write_effect(EffectResource.mental)
    return habit


async def update_focus_habit(
    db: AsyncSession, habit: MentalFocusHabit, data: dict
) -> MentalFocusHabit:
    if "title" in data and data["title"] is not None:
        habit.title = data["title"].strip()
    if "match_keywords" in data:
        habit.match_keywords = _clean_keywords(data.get("match_keywords"))
    if "active" in data and data["active"] is not None:
        habit.active = data["active"]
    if "sort_rank" in data and data["sort_rank"] is not None:
        habit.sort_rank = data["sort_rank"]
    await db.flush()
    await db.refresh(habit)
    write_effect(EffectResource.mental)
    return habit


async def delete_focus_habit(db: AsyncSession, habit: MentalFocusHabit) -> MentalFocusHabit:
    habit.active = False
    await db.flush()
    await db.refresh(habit)
    write_effect(EffectResource.mental)
    return habit


async def complete_focus_habit(
    db: AsyncSession,
    user_id: str,
    habit_id: str,
    day: date,
    *,
    source: str = "manual",
    source_id: str | None = None,
    evidence: str | None = None,
) -> MentalFocusHabitCompletion | None:
    habit = await get_focus_habit(db, user_id, habit_id)
    if habit is None:
        return None
    result = await db.execute(
        select(MentalFocusHabitCompletion).where(
            MentalFocusHabitCompletion.user_id == user_id,
            MentalFocusHabitCompletion.habit_id == habit_id,
            MentalFocusHabitCompletion.date == day,
        )
    )
    completion = result.scalar_one_or_none()
    if completion is None:
        completion = MentalFocusHabitCompletion(
            user_id=user_id,
            habit_id=habit_id,
            date=day,
            source=source,
            source_id=source_id,
            evidence=evidence,
        )
        db.add(completion)
    else:
        completion.status = "done"
        completion.source = source
        completion.source_id = source_id
        completion.evidence = evidence
    await db.flush()
    write_effect(EffectResource.mental)
    return completion


async def delete_focus_habit_completion(
    db: AsyncSession, user_id: str, habit_id: str, day: date
) -> bool:
    result = await db.execute(
        select(MentalFocusHabitCompletion).where(
            MentalFocusHabitCompletion.user_id == user_id,
            MentalFocusHabitCompletion.habit_id == habit_id,
            MentalFocusHabitCompletion.date == day,
        )
    )
    completion = result.scalar_one_or_none()
    if completion is None:
        return False
    await db.delete(completion)
    await db.flush()
    write_effect(EffectResource.mental)
    return True


async def list_focus_habit_completion_state(
    db: AsyncSession, user_id: str, day: date
) -> list[dict]:
    habits = [h for h in await list_focus_habits(db, user_id) if h.active]
    result = await db.execute(
        select(MentalFocusHabitCompletion).where(
            MentalFocusHabitCompletion.user_id == user_id,
            MentalFocusHabitCompletion.date == day,
        )
    )
    by_habit = {c.habit_id: c for c in result.scalars().all()}
    return [
        {
            "id": habit.id,
            "title": habit.title,
            "done": habit.id in by_habit,
            "source": by_habit[habit.id].source if habit.id in by_habit else None,
            "evidence": by_habit[habit.id].evidence if habit.id in by_habit else None,
        }
        for habit in habits
    ]


async def _focus_day_data(
    db: AsyncSession, user_id: str, day: date
) -> tuple[list, dict, int, float | None]:
    slots = [
        slot
        for slot in await list_slots_for_day(db, user_id, day)
        if slot.block_type in {"focus", "task"} and slot.ends_at is not None
    ]
    focus_windows = [(slot.starts_at, slot.ends_at) for slot in slots]
    wb = await wellbeing_summary(db, user_id, day, day, focus_blocks=focus_windows)
    logs = await list_mental_logs(db, user_id)
    day_logs = [
        log for log in logs if log.date == day and log.status in {"confirmed", "pending_review"}
    ]
    manual_focus_minutes = sum(
        (log.duration_minutes or 0) for log in day_logs if log.session_type == "focus"
    )
    quality_values = [log.mood_score for log in day_logs if log.mood_score is not None]
    quality = round(sum(quality_values) / len(quality_values), 1) if quality_values else None
    return slots, wb, manual_focus_minutes, quality


def _focus_summary_from_data(slots: list, wb: dict, manual_focus_minutes: int) -> dict:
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
        "today_focus_minutes": max(0, planned_total - slipped_total) + manual_focus_minutes,
        "in_block_distraction_minutes": _minutes(distraction_seconds),
        "in_block_distraction_opens": opens_total,
        "blocks": blocks,
    }


async def get_focus_summary(db: AsyncSession, user_id: str, day: date) -> dict:
    slots, wb, manual_focus_minutes, _ = await _focus_day_data(db, user_id, day)
    summary = _focus_summary_from_data(slots, wb, manual_focus_minutes)
    summary["required_focus_minutes"], _ = await list_focus_guideline_evidence(
        db, user_id, day, summary["today_focus_minutes"]
    )
    return summary


async def list_focus_guideline_evidence(
    db: AsyncSession, user_id: str, day: date, actual_minutes: int
) -> tuple[int | None, list[dict]]:
    guidelines = [
        guideline
        for guideline in await list_guidelines(db, user_id, status="active")
        if day.weekday() < len(guideline.dow_mask) and guideline.dow_mask[day.weekday()] != "-"
    ]
    targets = [
        target
        for guideline in guidelines
        if (target := parse_daily_focus_target(guideline.text)) is not None
    ]
    evidence: list[dict] = []
    for guideline in guidelines:
        target = parse_daily_focus_target(guideline.text)
        status = "awaiting_evidence"
        detail = "Awaiting evidence"
        if target is not None:
            remaining = max(0, target - actual_minutes)
            status = "on_track" if remaining == 0 else "behind"
            detail = "Target met" if remaining == 0 else f"{remaining}m remaining"
        evidence.append(
            {
                "id": guideline.id,
                "text": guideline.text,
                "status": status,
                "detail": detail,
            }
        )
    return max(targets, default=None), evidence


async def get_focus_dashboard(db: AsyncSession, user_id: str, day: date) -> dict:
    tz = await user_tz(db, user_id)
    slots, wb, manual_focus_minutes, quality = await _focus_day_data(db, user_id, day)
    focus_summary = _focus_summary_from_data(slots, wb, manual_focus_minutes)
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
            "quality_score": quality,
            "distraction_opens": opens_total or int(wb.get("totals", {}).get("opens", 0)),
            "slipped_minutes": focus_summary["in_block_distraction_minutes"],
        },
        "blocks": blocks,
        "top_distractions": top_distractions,
        "habits": await list_focus_habit_completion_state(db, user_id, day),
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


async def _day_ratings(
    db: AsyncSession, user_id: str, start: date, end: date
) -> dict[date, tuple[float | None, float | None]]:
    start_utc, _ = await day_bounds(db, user_id, start)
    _, end_utc = await day_bounds(db, user_id, end)
    tz = await user_tz(db, user_id)
    rows = await db.execute(
        select(
            TimeBlock.starts_at,
            SessionFeedback.focus_rating,
            SessionFeedback.work_rating,
        )
        .join(TimeBlock, TimeBlock.id == SessionFeedback.time_block_id)
        .where(
            SessionFeedback.user_id == user_id,
            TimeBlock.starts_at >= start_utc,
            TimeBlock.starts_at < end_utc,
        )
    )
    buckets: dict[date, dict[str, list[int]]] = {}
    for starts_at, focus_rating, work_rating in rows.all():
        if focus_rating is None or work_rating is None:
            continue
        # A stored block start is UTC; the trend is a local-day chart.
        key = to_local(starts_at, tz).date()
        bucket = buckets.setdefault(key, {"focus": [], "work": []})
        bucket["focus"].append(int(focus_rating))
        bucket["work"].append(int(work_rating))

    out: dict[date, tuple[float | None, float | None]] = {}
    for key, ratings in buckets.items():
        focus = ratings["focus"]
        work = ratings["work"]
        out[key] = (
            (sum(focus) / len(focus)) if focus else None,
            (sum(work) / len(work)) if work else None,
        )
    return out


async def compute_trend(db: AsyncSession, user_id: str, start: date, end: date) -> FocusTrend:
    ratings_by_day = await _day_ratings(db, user_id, start, end)
    follow_through = await compute_follow_through(db, user_id, start, end)
    wellbeing = await wellbeing_summary(db, user_id, start, end)

    top_ruptures = [
        FocusRupture(
            label=item.get("domain") or item.get("app_package") or "Unknown",
            opens=int(item.get("opens", 0)),
        )
        for item in sorted(
            wellbeing.get("by_domain", []),
            key=lambda item: int(item.get("opens", 0)),
            reverse=True,
        )[:3]
        if int(item.get("opens", 0)) > 0
    ]

    days: list[FocusTrendDay] = []
    quality_values = [
        focus_quality for focus_quality, _ in ratings_by_day.values() if focus_quality is not None
    ]
    baseline = (sum(quality_values) / len(quality_values)) if quality_values else None

    current = start
    planned_total = 0
    focused_total = 0
    tracked_days = 0
    while current <= end:
        dashboard = await get_focus_dashboard(db, user_id, current)
        summary = await get_focus_summary(db, user_id, current)
        day_wellbeing = await wellbeing_summary(db, user_id, current, current)
        day_ratings = ratings_by_day.get(current, (None, None))
        focus_quality = day_ratings[0]
        planned = int(dashboard["stats"]["planned_focus_minutes"])
        focused = int(dashboard["stats"]["actual_focus_minutes"])
        planned_total += planned
        focused_total += focused
        day_distraction_minutes = int(day_wellbeing.get("totals", {}).get("active_seconds", 0) / 60)
        if planned or focused or day_distraction_minutes or summary["in_block_distraction_minutes"]:
            tracked_days += 1
        days.append(
            FocusTrendDay(
                day=current.isoformat(),
                focus_quality=focus_quality,
                work_quality=day_ratings[1],
                planned_min=planned,
                focused_min=focused,
                opens=int(dashboard["stats"]["distraction_opens"]),
                below_baseline=bool(
                    baseline is not None and focus_quality is not None and focus_quality < baseline
                ),
                required_focus_minutes=summary["required_focus_minutes"],
                in_block_distraction_minutes=summary["in_block_distraction_minutes"],
                day_distraction_minutes=day_distraction_minutes,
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
    _, guidelines = await list_focus_guideline_evidence(
        db, user_id, day, focus_summary["today_focus_minutes"]
    )
    slots, _, _, _ = await _focus_day_data(db, user_id, day)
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
        "guidelines": guidelines,
        "habits": await list_focus_habit_completion_state(db, user_id, day),
        "progress": trend.model_dump(),
    }


async def complete_focus_habits_from_journal(
    db: AsyncSession, user_id: str, entry: InputSource
) -> int:
    habits = [h for h in await list_focus_habits(db, user_id) if h.active]
    count = 0
    for habit in habits:
        for keyword in habit.match_keywords or []:
            evidence = _completed_evidence(entry.content, keyword)
            if evidence is None:
                continue
            await complete_focus_habit(
                db,
                user_id,
                habit.id,
                entry.date,
                source="journal",
                source_id=entry.id,
                evidence=evidence,
            )
            count += 1
            break
    return count


async def list_mental_logs(db: AsyncSession, user_id: str) -> list[MentalFitnessLog]:
    return await _mental_logs.list(db, user_id)


async def list_recent_mental_logs(
    db: AsyncSession, user_id: str, days: int
) -> list[MentalFitnessLog]:
    return await _mental_logs.recent(
        db,
        user_id,
        days,
        today=await today(db, user_id),
        where=MentalFitnessLog.status.in_(RECENT_MENTAL_STATUSES),
    )


async def get_mental_log(db: AsyncSession, user_id: str, log_id: str) -> MentalFitnessLog | None:
    return await _mental_logs.get(db, user_id, log_id)


async def create_mental_log(db: AsyncSession, user_id: str, data: dict) -> MentalFitnessLog:
    log = await _mental_logs.create(db, user_id, data)
    write_effect(EffectResource.mental)
    return log


async def update_mental_log(
    db: AsyncSession, mental_log: MentalFitnessLog, data: dict
) -> MentalFitnessLog:
    updated = await _mental_logs.update(db, mental_log, data)
    write_effect(EffectResource.mental)
    return updated


async def delete_mental_log(db: AsyncSession, mental_log: MentalFitnessLog) -> None:
    await _mental_logs.delete(db, mental_log)
    write_effect(EffectResource.mental)
