"""Single read-boundary for the day plan (D-01, D-27).

Every downstream consumer (Phase 10 Planner UI, Phase 11 AI Day-Planner,
Phase 12 Telegram replan, future weekly summary) reads the day's plan
through this single boundary function.

Public API:
    compute_day(db, user_id, d) -> DayPlan
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from datetime import time as dt_time
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import _user_tz, day_bounds, week_bounds
from app.domains.gcal.service import list_events_for_day as gcal_list_events
from app.domains.guidelines.models import Guideline
from app.domains.guidelines.service import list_guidelines
from app.domains.mental.reality_overlay import get_reality_overlay
from app.domains.planner.models import TimeBlock
from app.domains.planner.schemas import (
    DayPlan,
    GuidelineProgressOut,
    RealityBlock,
    RuleProgress,
    RuleViolation,
    TaskSummaryOut,
    TimeBlockOut,
    TimeBudgetProgress,
)
from app.domains.planner.service import list_slots_for_day
from app.domains.tasks.models import Task
from app.domains.wellbeing.service import planner_day_wellbeing

logger = logging.getLogger(__name__)


async def compute_day(db: AsyncSession, user_id: str, d: date) -> DayPlan:
    """Compute the full day plan for a user on a given date.

    Returns a DayPlan Pydantic model with four data cuts:
    1. scheduled_blocks - visible time slots for the day
    2. gcal_events - verbatim GCal events (pass-through)
    3. unscheduled_tasks - pending tasks with no scheduled_date
    4. guidelines - progress evaluation for active guidelines
    """
    # 1. Get day window in UTC
    start_utc, end_utc = await day_bounds(db, user_id, d)

    # 2. Load scheduled blocks (planned + resolved, via service)
    day_blocks = await list_slots_for_day(db, user_id, start_utc, end_utc)
    reality_map = await get_reality_overlay(db, user_id, d)
    blocks_out = []
    for block in day_blocks:
        block_out = TimeBlockOut.model_validate(block)
        if block.block_type in {"focus", "task"}:
            reality = reality_map.get(str(block.id))
            if reality and reality["total_opens"] > 0:
                block_out.reality = RealityBlock(**reality)
        blocks_out.append(block_out)

    # 3. Load GCal events (verbatim pass-through, D-05)
    gcal_events = await gcal_list_events(db, user_id, d)

    # 4. Load unscheduled tasks (D-04)
    unscheduled_out = await _load_unscheduled_tasks(db, user_id, today=d)

    # 5. Evaluate guidelines (D-18 through D-24)
    tz = await _user_tz(db, user_id, d)
    guidelines_out = await _evaluate_guidelines(db, user_id, d, day_blocks, gcal_events, tz)

    # 6. Compute day-wide digital wellbeing
    focus_windows = [
        (block.starts_at, block.ends_at)
        for block in day_blocks
        if block.block_type in {"focus", "task"}
    ]
    dw_payload = await planner_day_wellbeing(db, user_id, d, focus_blocks=focus_windows)

    # 7. Assemble and return
    return DayPlan(
        date=d,
        scheduled_blocks=blocks_out,
        gcal_events=gcal_events,
        unscheduled_tasks=unscheduled_out,
        guidelines=guidelines_out,
        digital_wellbeing=dw_payload,
    )


async def _load_unscheduled_tasks(
    db: AsyncSession, user_id: str, today: date | None = None
) -> list[TaskSummaryOut]:
    """Query plannable tasks for the left rail (D-04).

    Three pools (MINUS tasks already placed on today's grid):
    1. Truly unscheduled: no scheduled_date, pending/confirmed status
    2. Overdue by due_date: due_date < today, not completed
    3. Stale scheduled: scheduled_date < today, never completed

    Tasks with scheduled_date == today are intentionally excluded — they are
    already scheduled and should not surface as unscheduled.
    """
    from sqlalchemy import or_

    from app.domains.planner.models import TimeBlock, time_block_tasks

    if today is None:
        today = date.today()

    # Find task IDs already assigned to today's time blocks
    start_utc, end_utc = await day_bounds(db, user_id, today)
    scheduled_task_ids_stmt = (
        select(time_block_tasks.c.task_id)
        .join(TimeBlock, TimeBlock.id == time_block_tasks.c.time_block_id)
        .where(
            TimeBlock.user_id == user_id,
            TimeBlock.status == "planned",
            TimeBlock.starts_at >= start_utc,
            TimeBlock.starts_at < end_utc,
        )
    )
    result = await db.execute(scheduled_task_ids_stmt)
    already_on_grid = {row[0] for row in result.fetchall()}

    stmt = (
        select(Task)
        .where(
            Task.user_id == user_id,
            Task.completed_at.is_(None),
            or_(
                # Pool 1: truly unscheduled
                (Task.scheduled_date.is_(None))
                & (Task.status.in_(["pending_review", "confirmed"])),
                # Pool 2: overdue — past due_date, not completed
                Task.due_date < today,
                # Pool 3: stale — scheduled for a past day, never completed
                Task.scheduled_date < today,
            ),
        )
        .order_by(Task.priority.asc(), Task.due_date.asc().nulls_last())
    )
    result = await db.execute(stmt)
    tasks = list(result.scalars().all())
    # Exclude tasks already placed on today's grid
    if already_on_grid:
        tasks = [t for t in tasks if t.id not in already_on_grid]
    return [TaskSummaryOut.model_validate(t) for t in tasks]


async def _evaluate_guidelines(
    db: AsyncSession,
    user_id: str,
    d: date,
    day_blocks: list[TimeBlock],
    gcal_events: list[dict],
    tz: ZoneInfo,
) -> list[GuidelineProgressOut]:
    """Evaluate all active guidelines for today (D-18 through D-24)."""
    guidelines = await list_guidelines(db, user_id, status="active")
    weekday_index = d.weekday()  # 0=Monday, matches dow_mask index

    results: list[GuidelineProgressOut] = []
    for guideline in guidelines:
        dow_applies_today = _check_dow_mask(guideline.dow_mask, weekday_index)

        if guideline.kind == "time_budget":
            progress = await _evaluate_time_budget(
                guideline, day_blocks, db, user_id, d, dow_applies_today
            )
            results.append(progress)
        elif guideline.kind == "rule":
            progress = _evaluate_rule(guideline, day_blocks, gcal_events, d, tz, dow_applies_today)
            results.append(progress)
        elif guideline.kind == "generic":
            if not dow_applies_today:
                from app.domains.planner.schemas import GenericProgress

                results.append(
                    GuidelineProgressOut(
                        guideline_id=guideline.id,
                        kind="generic",
                        is_hard=guideline.is_hard,
                        dow_applies_today=False,
                        generic=GenericProgress(text=guideline.params.get("text", "")),
                        rule_violations=[],
                    )
                )

    # Process active generic guidelines that apply today
    active_generic_today = [
        g for g in guidelines if g.kind == "generic" and _check_dow_mask(g.dow_mask, weekday_index)
    ]
    if active_generic_today:
        from app.ai.guideline_evaluator import audit_generic_reality
        from app.ai.llm import LiteLLMClient
        from app.config import settings
        from app.domains.planner.schemas import GenericProgress, RuleViolation
        from app.domains.sleep.models import SleepLog

        llm = LiteLLMClient(model=settings.simple_model, api_key=settings.llm_api_key)

        sleep_log_result = await db.execute(
            select(SleepLog).where(SleepLog.user_id == user_id, SleepLog.date == d)
        )
        sleep_log = sleep_log_result.scalars().first()

        audit_results = await audit_generic_reality(
            llm=llm,
            day_blocks=day_blocks,
            sleep_logs=sleep_log,
            generic_guidelines=active_generic_today,
        )

        for guideline in active_generic_today:
            audit = audit_results.get(guideline.id, {"status": "compliant", "reasoning": ""})
            violations = []
            if audit.get("status") == "violated":
                violations.append(
                    RuleViolation(
                        summary=guideline.params.get("text", ""),
                        reason=audit.get("reasoning", ""),
                    )
                )
            results.append(
                GuidelineProgressOut(
                    guideline_id=guideline.id,
                    kind="generic",
                    is_hard=guideline.is_hard,
                    dow_applies_today=True,
                    generic=GenericProgress(text=guideline.params.get("text", "")),
                    rule_violations=violations,
                )
            )

    return results


def _check_dow_mask(dow_mask: str, weekday_index: int) -> bool:
    """Check if dow_mask is active for the given weekday index (0=Monday)."""
    if weekday_index < 0 or weekday_index >= len(dow_mask):
        return False
    return dow_mask[weekday_index] != "-"


async def _evaluate_time_budget(
    guideline: Guideline,
    day_blocks: list[TimeBlock],
    db: AsyncSession,
    user_id: str,
    d: date,
    dow_applies_today: bool,
) -> GuidelineProgressOut:
    """Evaluate a time_budget guideline (D-19, D-20)."""
    params = guideline.params or {}
    category = params.get("category", "")
    target_minutes = params.get("target_minutes", 0)
    period = params.get("period", "daily")

    if not dow_applies_today:
        return GuidelineProgressOut(
            guideline_id=guideline.id,
            kind="time_budget",
            is_hard=guideline.is_hard,
            dow_applies_today=False,
            time_budget=TimeBudgetProgress(
                category=category,
                target_minutes=target_minutes,
                period=period,
                current_minutes=0.0,
            ),
        )

    if period == "daily":
        # Sum duration of today's planned slots with matching effort_category (D-19)
        current_minutes = _sum_block_minutes(day_blocks, category)
        return GuidelineProgressOut(
            guideline_id=guideline.id,
            kind="time_budget",
            is_hard=guideline.is_hard,
            dow_applies_today=True,
            time_budget=TimeBudgetProgress(
                category=category,
                target_minutes=target_minutes,
                period="daily",
                current_minutes=current_minutes,
            ),
        )
    else:
        # Weekly: query blocks across the whole week (D-20)
        week_start_utc, week_end_utc = await week_bounds(db, user_id, d)

        # Query weekly blocks for matching category
        result = await db.execute(
            select(TimeBlock).where(
                TimeBlock.user_id == user_id,
                TimeBlock.status == "planned",
                TimeBlock.effort_category == category,
                TimeBlock.starts_at >= week_start_utc,
                TimeBlock.starts_at < week_end_utc,
            )
        )
        week_blocks = list(result.scalars().all())
        current_minutes = _sum_block_minutes(week_blocks, category)

        # Compute week metadata
        monday = d - timedelta(days=d.weekday())
        days_elapsed = (d - monday).days + 1  # 1..7
        days_remaining = 7 - days_elapsed

        return GuidelineProgressOut(
            guideline_id=guideline.id,
            kind="time_budget",
            is_hard=guideline.is_hard,
            dow_applies_today=True,
            time_budget=TimeBudgetProgress(
                category=category,
                target_minutes=target_minutes,
                period="weekly",
                current_minutes=current_minutes,
                week_start=monday,
                days_elapsed=days_elapsed,
                days_remaining=days_remaining,
            ),
        )


def _evaluate_rule(
    guideline: Guideline,
    day_blocks: list[TimeBlock],
    gcal_events: list[dict],
    d: date,
    tz: ZoneInfo,
    dow_applies_today: bool,
) -> GuidelineProgressOut:
    """Evaluate a rule guideline (D-23)."""
    params = guideline.params or {}
    rule_type = params.get("type", "")
    start_time_str = params.get("start_time")
    end_time_str = params.get("end_time")

    rule = RuleProgress(
        type=rule_type,
        start_time=start_time_str,
        end_time=end_time_str,
    )

    if not dow_applies_today:
        return GuidelineProgressOut(
            guideline_id=guideline.id,
            kind="rule",
            is_hard=guideline.is_hard,
            dow_applies_today=False,
            rule=rule,
            rule_violations=[],
        )

    violations = _check_rule_violations(rule_type, params, gcal_events, day_blocks, tz)

    return GuidelineProgressOut(
        guideline_id=guideline.id,
        kind="rule",
        is_hard=guideline.is_hard,
        dow_applies_today=True,
        rule=rule,
        rule_violations=violations,
    )


def _check_rule_violations(
    rule_type: str,
    rule_params: dict,
    gcal_events: list[dict],
    day_blocks: list[TimeBlock],
    tz: ZoneInfo,
) -> list[RuleViolation]:
    """Check for violations against both gcal events and time_blocks (D-23)."""
    violations: list[RuleViolation] = []

    if rule_type == "no_meetings_before":
        boundary_str = rule_params.get("end_time") or rule_params.get("start_time", "")
        if not boundary_str:
            return violations
        boundary_time = _parse_time(boundary_str)
        if boundary_time is None:
            return violations

        # Check GCal events
        for event in gcal_events:
            if _is_all_day_event(event):
                continue
            event_start = _get_event_local_time(event, tz)
            if event_start is not None and event_start < boundary_time:
                violations.append(
                    RuleViolation(
                        gcal_event_id=event.get("id"),
                        summary=event.get("summary", "Untitled event"),
                        reason=(
                            f"Starts at {event_start.strftime('%H:%M')}"
                            f" which is before {boundary_str}"
                        ),
                    )
                )

        # Check time_blocks
        for block in day_blocks:
            if block.block_type not in ("task", "focus"):
                continue
            block_local_time = _block_local_time(block, tz)
            if block_local_time is not None and block_local_time < boundary_time:
                violations.append(
                    RuleViolation(
                        time_block_id=block.id,
                        summary=f"{block.block_type} block",
                        reason=(
                            f"Starts at {block_local_time.strftime('%H:%M')}"
                            f" which is before {boundary_str}"
                        ),
                    )
                )

    elif rule_type == "no_meetings_after":
        boundary_str = rule_params.get("start_time") or rule_params.get("end_time", "")
        if not boundary_str:
            return violations
        boundary_time = _parse_time(boundary_str)
        if boundary_time is None:
            return violations

        # Check GCal events
        for event in gcal_events:
            if _is_all_day_event(event):
                continue
            event_start = _get_event_local_time(event, tz)
            if event_start is not None and event_start >= boundary_time:
                violations.append(
                    RuleViolation(
                        gcal_event_id=event.get("id"),
                        summary=event.get("summary", "Untitled event"),
                        reason=(
                            f"Starts at {event_start.strftime('%H:%M')}"
                            f" which is at/after {boundary_str}"
                        ),
                    )
                )

        # Check time_blocks
        for block in day_blocks:
            if block.block_type not in ("task", "focus"):
                continue
            block_local_time = _block_local_time(block, tz)
            if block_local_time is not None and block_local_time >= boundary_time:
                violations.append(
                    RuleViolation(
                        time_block_id=block.id,
                        summary=f"{block.block_type} block",
                        reason=(
                            f"Starts at {block_local_time.strftime('%H:%M')}"
                            f" which is at/after {boundary_str}"
                        ),
                    )
                )

    elif rule_type == "protect_block":
        start_str = rule_params.get("start_time", "")
        end_str = rule_params.get("end_time", "")
        if not start_str or not end_str:
            return violations
        protect_start = _parse_time(start_str)
        protect_end = _parse_time(end_str)
        if protect_start is None or protect_end is None:
            return violations

        # Check GCal events overlapping the protected window
        for event in gcal_events:
            if _is_all_day_event(event):
                continue
            event_start = _get_event_local_time(event, tz)
            event_end = _get_event_local_end_time(event, tz)
            if event_start is None:
                continue
            if event_end is None:
                event_end = event_start
            # Overlap: event_start < protect_end AND event_end > protect_start
            if event_start < protect_end and event_end > protect_start:
                violations.append(
                    RuleViolation(
                        gcal_event_id=event.get("id"),
                        summary=event.get("summary", "Untitled event"),
                        reason=f"Overlaps protected block {start_str}-{end_str}",
                    )
                )

    return violations


def _sum_block_minutes(blocks: list[TimeBlock], category: str) -> float:
    """Sum duration in minutes for blocks matching the given effort_category."""
    total = 0.0
    for block in blocks:
        if block.effort_category == category:
            duration_secs = (block.ends_at - block.starts_at).total_seconds()
            total += duration_secs / 60.0
    return total


def _parse_time(time_str: str) -> dt_time | None:
    """Parse HH:MM string to time object."""
    try:
        parts = time_str.split(":")
        return dt_time(int(parts[0]), int(parts[1]))
    except (ValueError, IndexError):
        return None


def _is_all_day_event(event: dict) -> bool:
    """Check if a gcal event is all-day (no time component)."""
    return event.get("all_day", False) or event.get("is_all_day", False)


def _get_event_local_time(event: dict, tz: ZoneInfo) -> dt_time | None:
    """Extract the local start time from a gcal event dict."""
    start = event.get("start_dt") or event.get("start")
    if start is None:
        return None
    if isinstance(start, datetime):
        return start.astimezone(tz).time()
    if isinstance(start, str):
        try:
            dt = datetime.fromisoformat(start)
            return dt.astimezone(tz).time()
        except (ValueError, TypeError):
            return None
    return None


def _get_event_local_end_time(event: dict, tz: ZoneInfo) -> dt_time | None:
    """Extract the local end time from a gcal event dict."""
    end = event.get("end_dt") or event.get("end")
    if end is None:
        return None
    if isinstance(end, datetime):
        return end.astimezone(tz).time()
    if isinstance(end, str):
        try:
            dt = datetime.fromisoformat(end)
            return dt.astimezone(tz).time()
        except (ValueError, TypeError):
            return None
    return None


def _block_local_time(block: TimeBlock, tz: ZoneInfo) -> dt_time | None:
    """Get the local start time of a time block."""
    if block.starts_at is None:
        return None
    # starts_at is stored as UTC-aware or naive-UTC
    starts = block.starts_at
    if starts.tzinfo is None:
        from datetime import UTC

        starts = starts.replace(tzinfo=UTC)
    return starts.astimezone(tz).time()
