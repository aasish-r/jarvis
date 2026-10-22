"""Single read-boundary for the day plan (D-01, D-27).

Every downstream consumer (Phase 10 Planner UI, Phase 11 AI Day-Planner,
Phase 12 Telegram replan, future weekly summary) reads the day's plan
through this single boundary function.

Public API:
    compute_day(db, user_id, d) -> DayPlan
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds, today, user_tz
from app.domains.gcal.service import list_events_for_day as gcal_list_events
from app.domains.guidelines.service import list_guidelines
from app.domains.mental.reality_overlay import get_reality_overlay
from app.domains.mental.service import get_focus_summary
from app.domains.planner.models import TimeBlock, time_block_tasks
from app.domains.planner.recurrence import ensure_series_materialized
from app.domains.planner.schemas import (
    DayPlan,
    GenericProgress,
    GuidelineProgressOut,
    RealityBlock,
    TaskSummaryOut,
    TimeBlockOut,
)
from app.domains.planner.service import list_slots_for_day
from app.domains.tasks.service import plannable_tasks
from app.domains.wellbeing.service import planner_day_wellbeing

logger = logging.getLogger(__name__)


async def compute_day(db: AsyncSession, user_id: str, d: date) -> DayPlan:
    """Compute the full day plan for a user on a given date."""
    start_utc, end_utc = await day_bounds(db, user_id, d)

    materialize_through = max(d, await today(db, user_id) + timedelta(days=2))
    await ensure_series_materialized(db, user_id, materialize_through)

    day_blocks = await list_slots_for_day(db, user_id, d)
    tz = await user_tz(db, user_id)
    reality_map = await get_reality_overlay(db, user_id, d)
    blocks_out = []
    for block in day_blocks:
        block_out = TimeBlockOut.model_validate(block)
        block_out = block_out.model_copy(
            update={
                "starts_at": block_out.starts_at.astimezone(tz),
                "ends_at": block_out.ends_at.astimezone(tz) if block_out.ends_at else None,
            }
        )
        if block.block_type in {"focus", "task"}:
            reality = reality_map.get(str(block.id))
            if reality and reality["total_opens"] > 0:
                block_out.reality = RealityBlock(**reality)
        blocks_out.append(block_out)

    gcal_events = await gcal_list_events(db, user_id, d)
    unscheduled_out = await _load_unscheduled_tasks(db, user_id, for_today=d)
    guidelines_out = await _evaluate_guidelines(db, user_id, d, day_blocks, gcal_events, tz)

    focus_windows = [
        (block.starts_at, block.ends_at)
        for block in day_blocks
        if block.block_type in {"focus", "task"} and block.ends_at is not None
    ]
    dw_payload = await planner_day_wellbeing(db, user_id, d, focus_blocks=focus_windows)
    focus_summary = await get_focus_summary(db, user_id, d)
    focus_blocks_out = [
        {
            "id": block.id,
            "title": block.title,
            "status": summary_block["status"],
            "distraction_minutes": summary_block["distraction_minutes"],
        }
        for block, summary_block in zip(
            [block for block in day_blocks if block.block_type in {"focus", "task"}],
            focus_summary["blocks"],
            strict=False,
        )
    ]

    return DayPlan(
        date=d,
        scheduled_blocks=blocks_out,
        gcal_events=gcal_events,
        unscheduled_tasks=unscheduled_out,
        guidelines=guidelines_out,
        digital_wellbeing={
            "segments": [
                {
                    key: segment[key]
                    for key in (
                        "start",
                        "end",
                        "opens",
                        "active_minutes",
                        "overlaps_planned_focus",
                    )
                }
                for segment in dw_payload["segments"]
            ],
            "focus_block_compliance": focus_summary["blocks"],
            "focus_summary": {**focus_summary, "blocks": focus_blocks_out},
        },
    )


async def _tasks_already_on_grid(db: AsyncSession, user_id: str, day: date) -> set[str]:
    """Task ids attached to a planned block on ``day`` — a planner-owned lookup.

    Which tasks sit on the grid is a planner fact; *which* tasks the day owes is
    the tasks domain's (``plannable_tasks``). Keeping the grid lookup here lets
    the planner pass the ids as ``exclude_ids`` instead of reaching into the
    tasks predicate, so ``tasks`` never imports ``planner`` (ADR-0020).
    """
    start_utc, end_utc = await day_bounds(db, user_id, day)
    result = await db.execute(
        select(time_block_tasks.c.task_id)
        .join(TimeBlock, TimeBlock.id == time_block_tasks.c.time_block_id)
        .where(
            TimeBlock.user_id == user_id,
            TimeBlock.status == "planned",
            TimeBlock.starts_at >= start_utc,
            TimeBlock.starts_at < end_utc,
        )
    )
    return {row[0] for row in result.fetchall()}


async def _load_unscheduled_tasks(
    db: AsyncSession, user_id: str, for_today: date | None = None
) -> list[TaskSummaryOut]:
    """The day's rail of tasks it still owes (D-04).

    The tasks domain owns the day predicate, the soft-delete/completed
    exclusions, and the ordering; the planner owns only the grid lookup that
    keeps tasks already scheduled into a block out of the rail.
    """
    if for_today is None:
        for_today = await today(db, user_id)
    already_on_grid = await _tasks_already_on_grid(db, user_id, for_today)
    tasks = await plannable_tasks(db, user_id, for_today, exclude_ids=already_on_grid)
    return [TaskSummaryOut.model_validate(t) for t in tasks]


async def _evaluate_guidelines(
    db: AsyncSession,
    user_id: str,
    d: date,
    day_blocks: list[TimeBlock],
    gcal_events: list[dict],
    tz: ZoneInfo,
) -> list[GuidelineProgressOut]:
    """Evaluate active generic guidelines for today."""
    del gcal_events, tz

    guidelines = await list_guidelines(db, user_id, status="active")
    weekday_index = d.weekday()

    results: list[GuidelineProgressOut] = []
    active_generic_today = []
    for guideline in guidelines:
        if guideline.kind != "generic":
            continue
        if _check_dow_mask(guideline.dow_mask, weekday_index):
            active_generic_today.append(guideline)
            continue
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

    if not active_generic_today:
        return results

    from app.ai.guideline_evaluator import audit_generic_reality
    from app.ai.llm import get_llm_client
    from app.config import settings
    from app.domains.planner.schemas import RuleViolation
    from app.domains.sleep.models import SleepLog

    llm = get_llm_client(model=settings.simple_model)
    sleep_log_result = await db.execute(
        select(SleepLog).where(SleepLog.user_id == user_id, SleepLog.date == d)
    )
    sleep_log = sleep_log_result.scalars().first()

    audit_results = await audit_generic_reality(
        llm=llm,
        day_blocks=day_blocks,
        sleep_logs=sleep_log,
        generic_guidelines=active_generic_today,
        tz=await user_tz(db, user_id),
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
