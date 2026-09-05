import logging
import re
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import InputSource
from app.domains.guidelines.service import list_guidelines
from app.domains.mental.models import MentalFitnessLog, MentalFocusHabit, MentalFocusHabitCompletion
from app.domains.planner.service import list_slots_for_day
from app.domains.wellbeing.service import summary as wellbeing_summary

logger = logging.getLogger(__name__)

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

_ANDROID_APP_LABELS = {
    "com.instagram.android": "Instagram",
    "com.twitter.android": "X",
    "com.reddit.frontpage": "Reddit",
    "com.zhiliaoapp.musically": "TikTok",
    "com.facebook.katana": "Facebook",
    "org.telegram.messenger": "Telegram",
    "com.snapchat.android": "Snapchat",
    "com.whatsapp": "WhatsApp",
    "com.google.android.youtube": "YouTube",
    "com.netflix.mediaclient": "Netflix",
    "com.spotify.music": "Spotify",
    "com.google.android.apps.magazines": "Google News",
    "flipboard.app": "Flipboard",
    "com.linkedin.android": "LinkedIn",
    "com.slack": "Slack",
}

_YOUTUBE_WEB = "youtube.com"
_YOUTUBE_ANDROID = "com.google.android.youtube"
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


def _source_label(item: dict) -> str:
    domain = item.get("domain")
    if domain:
        if str(domain).lower() == _YOUTUBE_WEB:
            return "YouTube"
        return str(domain)
    package = item.get("app_package") or ""
    if package.lower() == _YOUTUBE_ANDROID:
        return "YouTube"
    if package in _ANDROID_APP_LABELS:
        return _ANDROID_APP_LABELS[package]
    friendly = package.rsplit(".", 1)[-1].replace("_", " ").strip()
    return friendly.title() if friendly else "Unknown app"


def _source_bucket_key(item: dict) -> str:
    domain = str(item.get("domain") or "").lower()
    package = str(item.get("app_package") or "").lower()
    if domain == _YOUTUBE_WEB or package == _YOUTUBE_ANDROID:
        return "youtube"
    if domain:
        return f"domain:{domain}"
    if package:
        return f"app:{package}"
    return "unknown"


def _day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, datetime.min.time(), tzinfo=UTC)
    return start, start + timedelta(days=1)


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
    return habit


async def delete_focus_habit(db: AsyncSession, habit: MentalFocusHabit) -> MentalFocusHabit:
    habit.active = False
    await db.flush()
    await db.refresh(habit)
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
                "start_time": slot.starts_at.strftime("%H:%M"),
                "end_time": slot.ends_at.strftime("%H:%M"),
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
                "label": _source_label(item),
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


async def get_focus_overview(db: AsyncSession, user_id: str, day: date, *, weeks: int = 2) -> dict:
    from app.domains.mental.coach_service import get_focus_coach
    from app.domains.wellbeing.service import planner_day_wellbeing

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
            key, {"label": _source_label(item), "opens": 0, "active_minutes": 0}
        )
        source["opens"] += int(item.get("opens", 0))
        source["active_minutes"] += _minutes(int(item.get("active_seconds", 0)))
    coach = await get_focus_coach(db, user_id, weeks=weeks, end=day)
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
        "progress": coach.trend.model_dump(),
        "coaching": coach.suggestions,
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
    result = await db.execute(select(MentalFitnessLog).where(MentalFitnessLog.user_id == user_id))
    logs = list(result.scalars().all())
    logger.debug("Listed mental logs user=%s count=%d", user_id, len(logs))
    return logs


async def get_mental_log(db: AsyncSession, user_id: str, log_id: str) -> MentalFitnessLog | None:
    result = await db.execute(
        select(MentalFitnessLog).where(
            MentalFitnessLog.id == log_id, MentalFitnessLog.user_id == user_id
        )
    )
    return result.scalar_one_or_none()


async def create_mental_log(db: AsyncSession, user_id: str, data: dict) -> MentalFitnessLog:
    mental_log = MentalFitnessLog(user_id=user_id, **data)
    db.add(mental_log)
    await db.flush()
    logger.info("Mental log created id=%s user=%s", mental_log.id, user_id)
    return mental_log


async def update_mental_log(
    db: AsyncSession, mental_log: MentalFitnessLog, data: dict
) -> MentalFitnessLog:
    for key, value in data.items():
        setattr(mental_log, key, value)
    await db.flush()
    await db.refresh(mental_log)
    logger.info("Mental log updated id=%s user=%s", mental_log.id, mental_log.user_id)
    return mental_log


async def delete_mental_log(db: AsyncSession, mental_log: MentalFitnessLog) -> None:
    logger.info("Mental log deleted id=%s user=%s", mental_log.id, mental_log.user_id)
    await db.delete(mental_log)
    await db.flush()
