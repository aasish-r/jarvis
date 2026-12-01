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

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds, today, user_tz
from app.domains.gcal.service import list_events_for_day as gcal_list_events
from app.domains.mental.reality_overlay import get_reality_overlay
from app.domains.mental.service import get_focus_summary
from app.domains.planner.models import TimeBlock, time_block_tasks
from app.domains.planner.recurrence import ensure_series_materialized
from app.domains.planner.schemas import (
    DayPlan,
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
        if block.block_type == "focus":
            reality = reality_map.get(str(block.id))
            if reality and reality["total_opens"] > 0:
                block_out.reality = RealityBlock(**reality)
        blocks_out.append(block_out)

    gcal_events = await gcal_list_events(db, user_id, d)
    unscheduled_out = await _load_unscheduled_tasks(db, user_id, for_today=d)

    focus_windows = [
        (block.starts_at, block.ends_at)
        for block in day_blocks
        if block.block_type == "focus" and block.ends_at is not None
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
            [block for block in day_blocks if block.block_type == "focus"],
            focus_summary["blocks"],
            strict=False,
        )
    ]

    return DayPlan(
        date=d,
        scheduled_blocks=blocks_out,
        gcal_events=gcal_events,
        unscheduled_tasks=unscheduled_out,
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
