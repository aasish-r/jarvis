"""Rule-based focus coach signals."""

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.mental.schemas import FocusSignal
from app.domains.planner.models import SessionFeedback, TimeBlock
from app.domains.wellbeing.service import summary as wellbeing_summary

FOCUS_BLOCK_TYPES = {"focus", "task"}

TIME_OF_DAY_MIN_PER_BUCKET = 3
TIME_OF_DAY_MIN_GAP = 1.0
RELIABLE_CATEGORY_MIN_SESSIONS = 5
RUPTURE_MIN_OPENS_PER_WEEK = 20
FOLLOW_THROUGH_DROP_PTS = 0.15


def _start_of_day(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


def _end_exclusive(day: date) -> datetime:
    return _start_of_day(day) + timedelta(days=1)


def _bucket_for_hour(hour: int) -> str:
    if hour < 12:
        return "morning"
    if hour < 17:
        return "afternoon"
    return "evening"


async def detect_time_of_day_quality(
    db: AsyncSession, user_id: str, start: date, end: date
) -> FocusSignal | None:
    rows = await db.execute(
        select(SessionFeedback.focus_rating, TimeBlock.starts_at)
        .join(TimeBlock, TimeBlock.id == SessionFeedback.time_block_id)
        .where(
            SessionFeedback.user_id == user_id,
            TimeBlock.starts_at >= _start_of_day(start),
            TimeBlock.starts_at < _end_exclusive(end),
            SessionFeedback.focus_rating.is_not(None),
        )
    )
    by_bucket: dict[str, list[int]] = defaultdict(list)
    for rating, starts_at in rows.all():
        by_bucket[_bucket_for_hour(starts_at.hour)].append(rating)

    all_ratings = [rating for ratings in by_bucket.values() for rating in ratings]
    if len(all_ratings) < TIME_OF_DAY_MIN_PER_BUCKET * 2:
        return None

    overall = sum(all_ratings) / len(all_ratings)
    best_bucket = None
    best_mean = 0.0
    best_gap = 0.0
    for bucket, ratings in by_bucket.items():
        if len(ratings) < TIME_OF_DAY_MIN_PER_BUCKET:
            continue
        mean = sum(ratings) / len(ratings)
        gap = mean - overall
        if abs(gap) >= TIME_OF_DAY_MIN_GAP and abs(gap) >= abs(best_gap):
            best_bucket = bucket
            best_mean = mean
            best_gap = gap

    if best_bucket is None:
        return None

    direction = "sharper" if best_gap > 0 else "heavier"
    guidance = "Protect deep work here." if best_gap > 0 else "Consider moving deep work earlier."
    return FocusSignal(
        kind="time_of_day_quality",
        headline=f"Your {best_bucket}s are {direction}",
        body=(
            f"Mean focus rating {best_mean:.1f} in the {best_bucket}, "
            f"vs {overall:.1f} overall. {guidance}"
        ),
        evidence="focus_rating by time-of-day, last 2 weeks",
        comparison={
            "best_bucket": best_bucket,
            "best_mean": best_mean,
            "overall_mean": overall,
        },
    )


async def detect_reliable_category(
    db: AsyncSession, user_id: str, start: date, end: date
) -> FocusSignal | None:
    rows = await db.execute(
        select(TimeBlock.effort_category, TimeBlock.status).where(
            TimeBlock.user_id == user_id,
            TimeBlock.block_type.in_(FOCUS_BLOCK_TYPES),
            TimeBlock.starts_at >= _start_of_day(start),
            TimeBlock.starts_at < _end_exclusive(end),
            TimeBlock.status.in_(["done", "missed"]),
            TimeBlock.effort_category.is_not(None),
        )
    )
    totals: dict[str, dict[str, int]] = defaultdict(lambda: {"done": 0, "missed": 0})
    for category, status in rows.all():
        totals[str(category)][status] += 1

    best_category = None
    best_rate = -1.0
    best_total = 0
    for category, counts in totals.items():
        total = counts["done"] + counts["missed"]
        if total < RELIABLE_CATEGORY_MIN_SESSIONS:
            continue
        rate = counts["done"] / total
        if rate > best_rate:
            best_category = category
            best_rate = rate
            best_total = total

    if best_category is None or best_rate < 0.6:
        return None

    return FocusSignal(
        kind="reliable_category",
        headline=f"You follow through on {best_category}",
        body=f"{best_rate * 100:.0f}% done-rate across {best_total} {best_category} sessions.",
        evidence="session outcomes by effort_category",
        comparison={"category": best_category, "done_rate": best_rate},
    )


async def detect_top_rupture_source(
    db: AsyncSession, user_id: str, start: date, end: date
) -> FocusSignal | None:
    rows = await db.execute(
        select(TimeBlock.starts_at, TimeBlock.ends_at).where(
            TimeBlock.user_id == user_id,
            TimeBlock.block_type.in_(FOCUS_BLOCK_TYPES),
            TimeBlock.starts_at >= _start_of_day(start),
            TimeBlock.starts_at < _end_exclusive(end),
            TimeBlock.ends_at.is_not(None),
        )
    )
    focus_blocks = [(starts_at, ends_at) for starts_at, ends_at in rows.all()]
    if not focus_blocks:
        return None

    wellbeing = await wellbeing_summary(db, user_id, start, end, focus_blocks=focus_blocks)
    by_domain = wellbeing.get("by_domain", [])
    if not by_domain:
        return None

    top = max(by_domain, key=lambda item: int(item.get("opens", 0)))
    opens = int(top.get("opens", 0))
    weeks = max(1, ((end - start).days + 1 + 6) // 7)
    if opens < RUPTURE_MIN_OPENS_PER_WEEK * weeks:
        return None

    label = top.get("domain") or top.get("app_package") or "Unknown"
    return FocusSignal(
        kind="top_rupture_source",
        headline=f"{label} keeps pulling you out",
        body=f"{opens} opens during planned focus blocks this window.",
        evidence="wellbeing events during focus/task blocks",
        comparison={"label": label, "opens": opens},
    )


async def detect_follow_through_drop(
    db: AsyncSession, user_id: str, start: date, end: date
) -> FocusSignal | None:
    async def _rate(window_start: date, window_end: date) -> float | None:
        rows = await db.execute(
            select(TimeBlock.status).where(
                TimeBlock.user_id == user_id,
                TimeBlock.block_type.in_(FOCUS_BLOCK_TYPES),
                TimeBlock.starts_at >= _start_of_day(window_start),
                TimeBlock.starts_at < _end_exclusive(window_end),
                TimeBlock.status.in_(["done", "missed"]),
            )
        )
        done = 0
        missed = 0
        for (status,) in rows.all():
            if status == "done":
                done += 1
            else:
                missed += 1
        total = done + missed
        return None if total == 0 else done / total

    window_days = (end - start).days + 1
    prior_end = start - timedelta(days=1)
    prior_start = start - timedelta(days=window_days)
    current_rate = await _rate(start, end)
    prior_rate = await _rate(prior_start, prior_end)
    if current_rate is None or prior_rate is None:
        return None
    if prior_rate - current_rate < FOLLOW_THROUGH_DROP_PTS:
        return None

    return FocusSignal(
        kind="follow_through_drop",
        headline="Follow-through slipped this window",
        body=f"{current_rate * 100:.0f}% done now vs {prior_rate * 100:.0f}% the prior window.",
        evidence="session outcomes, this week vs last",
        comparison={"current_rate": current_rate, "prior_rate": prior_rate},
    )
