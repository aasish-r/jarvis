"""Assembly helpers for the focus coach endpoint."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.focus_coach_composer import FocusCoachComposer
from app.ai.llm import LLMClient, get_llm_client
from app.config import settings
from app.core.time import today as user_today
from app.domains.mental.coach_signals import (
    detect_follow_through_drop,
    detect_reliable_category,
    detect_time_of_day_quality,
    detect_top_rupture_source,
)
from app.domains.mental.schemas import (
    FocusCoachResponse,
    FocusCoachToday,
    FocusCoachTodaySession,
    FocusFollowThrough,
    FocusPlanVsReality,
    FocusRupture,
    FocusSuggestion,
    FocusTrend,
    FocusTrendDay,
)
from app.domains.mental.service import get_focus_dashboard, get_focus_summary
from app.domains.planner.models import SessionFeedback, TimeBlock
from app.domains.wellbeing.service import summary as wellbeing_summary

logger = logging.getLogger(__name__)

_COACH_BLOCK_TYPES = {"focus", "task"}


def _start_of_day(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


def _end_exclusive(day: date) -> datetime:
    return _start_of_day(day) + timedelta(days=1)


async def compute_follow_through(
    db: AsyncSession, user_id: str, start: date, end: date
) -> FocusFollowThrough:
    rows = await db.execute(
        select(TimeBlock.status, func.count())
        .where(
            TimeBlock.user_id == user_id,
            TimeBlock.block_type.in_(_COACH_BLOCK_TYPES),
            TimeBlock.starts_at >= _start_of_day(start),
            TimeBlock.starts_at < _end_exclusive(end),
            TimeBlock.status.in_(["done", "missed"]),
        )
        .group_by(TimeBlock.status)
    )
    counts = {status: count for status, count in rows.all()}
    done = int(counts.get("done", 0))
    missed = int(counts.get("missed", 0))
    total = done + missed
    return FocusFollowThrough(done=done, missed=missed, rate=(done / total) if total else 0.0)


async def _day_ratings(
    db: AsyncSession, user_id: str, start: date, end: date
) -> dict[date, tuple[float | None, float | None]]:
    rows = await db.execute(
        select(
            TimeBlock.starts_at,
            SessionFeedback.focus_rating,
            SessionFeedback.work_rating,
        )
        .join(TimeBlock, TimeBlock.id == SessionFeedback.time_block_id)
        .where(
            SessionFeedback.user_id == user_id,
            TimeBlock.starts_at >= _start_of_day(start),
            TimeBlock.starts_at < _end_exclusive(end),
        )
    )
    buckets: dict[date, dict[str, list[int]]] = {}
    for starts_at, focus_rating, work_rating in rows.all():
        if focus_rating is None or work_rating is None:
            continue
        key = starts_at.date()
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


async def build_today_drillin(db: AsyncSession, user_id: str, day: date) -> FocusCoachToday:
    dashboard = await get_focus_dashboard(db, user_id, day)
    rows = await db.execute(
        select(TimeBlock, SessionFeedback)
        .outerjoin(SessionFeedback, SessionFeedback.time_block_id == TimeBlock.id)
        .where(
            TimeBlock.user_id == user_id,
            TimeBlock.block_type.in_(_COACH_BLOCK_TYPES),
            TimeBlock.starts_at >= _start_of_day(day),
            TimeBlock.starts_at < _end_exclusive(day),
        )
        .order_by(TimeBlock.starts_at.asc())
    )
    by_block_id = {block.id: (block, feedback) for block, feedback in rows.all()}

    sessions: list[FocusCoachTodaySession] = []
    for item in dashboard["blocks"]:
        block, feedback = by_block_id.get(item["id"], (None, None))
        sessions.append(
            FocusCoachTodaySession(
                block_id=item["id"],
                title=item["title"],
                start=item["start_time"],
                end=item["end_time"],
                status=getattr(block, "status", None),
                feedback=(
                    {
                        "focus_rating": feedback.focus_rating,
                        "work_rating": feedback.work_rating,
                        "missed_reason": feedback.missed_reason,
                        "note": feedback.note,
                    }
                    if feedback is not None
                    else None
                ),
            )
        )
    return FocusCoachToday(sessions=sessions)


def _fallback_suggestion(signal) -> FocusSuggestion:
    return FocusSuggestion(
        kind=signal.kind,
        headline=signal.headline,
        body=signal.body,
        evidence=signal.evidence,
        composed=False,
    )


async def get_focus_coach(
    db: AsyncSession,
    user_id: str,
    *,
    weeks: int = 2,
    end: date | None = None,
    llm: LLMClient | None = None,
) -> FocusCoachResponse:
    end = end or await user_today(db, user_id)
    start = end - timedelta(days=(weeks * 7) - 1)
    trend = await compute_trend(db, user_id, start, end)
    today = await build_today_drillin(db, user_id, end)

    signals = []
    for detector in (
        detect_time_of_day_quality,
        detect_top_rupture_source,
        detect_reliable_category,
        detect_follow_through_drop,
    ):
        signal = await detector(db, user_id, start, end)
        if signal is not None:
            signals.append(signal)

    if not signals:
        return FocusCoachResponse(suggestions=[], trend=trend, today=today)

    llm = llm or get_llm_client(model=settings.simple_model)
    composer = FocusCoachComposer(llm)
    suggestions: list[FocusSuggestion] = []
    for signal in signals[:3]:
        try:
            composed = await composer.compose(
                signal,
                trend_context={
                    "window_weeks": weeks,
                    "follow_through_rate": trend.follow_through.rate,
                },
            )
            await log_llm_call(
                db,
                user_id,
                action_type="focus_coach_compose",
                input_summary=signal.body,
                output_data={"headline": composed.headline, "body": composed.body},
                model_used=getattr(llm, "model", settings.simple_model),
            )
            suggestions.append(
                FocusSuggestion(
                    kind=signal.kind,
                    headline=composed.headline,
                    body=composed.body,
                    evidence=signal.evidence,
                    composed=True,
                )
            )
        except Exception:
            logger.warning("Focus coach composer failed for %s; using fallback", signal.kind)
            suggestions.append(_fallback_suggestion(signal))

    return FocusCoachResponse(suggestions=suggestions, trend=trend, today=today)
