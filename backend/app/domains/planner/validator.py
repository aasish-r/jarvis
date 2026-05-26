"""Deterministic validator for AI-proposed day plans (D-06, PITFALLS #3).

Pure function module — no DB calls. Receives pre-fetched data from compute_day
and checks hard constraints: GCal overlaps, block mutual overlaps (except
parallel tasks), day boundary violations, and hard guideline violations.

Public API:
    validate_proposed_plan(proposed, gcal_events, guidelines,
        day_start_time, day_end_time) -> ValidationResult
"""

from __future__ import annotations

from pydantic import BaseModel

from app.ai.schemas import ProposedDayPlan
from app.domains.planner.schemas import GuidelineProgressOut


class HardViolation(BaseModel):
    block_index: int
    constraint: str  # "gcal_overlap" | "block_overlap" | "day_boundary" | "hard_guideline"
    detail: str


class SoftWarning(BaseModel):
    block_index: int
    guideline_id: str
    detail: str


class ValidationResult(BaseModel):
    is_valid: bool
    hard_violations: list[HardViolation] = []
    soft_warnings: list[SoftWarning] = []


def _parse_hhmm(time_str: str) -> tuple[int, int]:
    """Parse 'HH:MM' into (hours, minutes) tuple."""
    parts = time_str.split(":")
    return int(parts[0]), int(parts[1])


def _time_to_minutes(time_str: str) -> int:
    """Convert 'HH:MM' to minutes since midnight for easy comparison."""
    h, m = _parse_hhmm(time_str)
    return h * 60 + m


def _ranges_overlap(start1: int, end1: int, start2: int, end2: int) -> bool:
    """Check if two [start, end) ranges overlap."""
    return start1 < end2 and start2 < end1


def _get_gcal_event_times(event: dict) -> tuple[int, int] | None:
    """Extract start/end minutes from a gcal event dict.

    Returns None for all-day events.
    """
    if event.get("all_day", False) or event.get("is_all_day", False):
        return None

    start = event.get("start_dt") or event.get("start")
    end = event.get("end_dt") or event.get("end")

    if start is None or end is None:
        return None

    start_minutes = _extract_time_minutes(start)
    end_minutes = _extract_time_minutes(end)

    if start_minutes is None or end_minutes is None:
        return None

    return start_minutes, end_minutes


def _extract_time_minutes(value: object) -> int | None:
    """Extract minutes-since-midnight from a datetime, time, or ISO string."""
    from datetime import datetime
    from datetime import time as dt_time

    if isinstance(value, datetime):
        return value.hour * 60 + value.minute
    if isinstance(value, dt_time):
        return value.hour * 60 + value.minute
    if isinstance(value, str):
        # Try HH:MM format first
        if len(value) <= 5 and ":" in value:
            try:
                h, m = _parse_hhmm(value)
                return h * 60 + m
            except (ValueError, IndexError):
                pass
        # Try ISO datetime string
        try:
            dt = datetime.fromisoformat(value)
            return dt.hour * 60 + dt.minute
        except (ValueError, TypeError):
            return None
    return None


def validate_proposed_plan(
    proposed: ProposedDayPlan,
    gcal_events: list[dict],
    guidelines: list[GuidelineProgressOut],
    day_start_time: str,
    day_end_time: str,
) -> ValidationResult:
    """Validate a proposed day plan against hard constraints (D-06).

    Hard constraints (trigger retry):
      (a) No overlap with GCal events
      (b) No overlap between proposed blocks (unless parallel tasks)
      (c) Blocks fit within day boundaries
      (d) Hard guideline violations

    Soft violations (warnings only):
      - Non-hard guideline violations
    """
    hard_violations: list[HardViolation] = []
    soft_warnings: list[SoftWarning] = []

    day_start_min = _time_to_minutes(day_start_time)
    day_end_min = _time_to_minutes(day_end_time)

    # Pre-compute proposed block time ranges
    block_ranges: list[tuple[int, int]] = []
    for block in proposed.blocks:
        start_min = _time_to_minutes(block.starts_at)
        end_min = _time_to_minutes(block.ends_at)
        block_ranges.append((start_min, end_min))

    # Pre-compute gcal event time ranges (skip all-day events)
    gcal_ranges: list[tuple[int, int]] = []
    for event in gcal_events:
        times = _get_gcal_event_times(event)
        if times is not None:
            gcal_ranges.append(times)

    for i, block in enumerate(proposed.blocks):
        block_start, block_end = block_ranges[i]

        # (c) Day boundary check
        if block_start < day_start_min:
            hard_violations.append(
                HardViolation(
                    block_index=i,
                    constraint="day_boundary",
                    detail=(
                        f"Block starts at {block.starts_at} which is before "
                        f"day start {day_start_time}"
                    ),
                )
            )
        if block_end > day_end_min:
            hard_violations.append(
                HardViolation(
                    block_index=i,
                    constraint="day_boundary",
                    detail=f"Block ends at {block.ends_at} which is after day end {day_end_time}",
                )
            )

        # (a) GCal overlap check
        for gcal_start, gcal_end in gcal_ranges:
            if _ranges_overlap(block_start, block_end, gcal_start, gcal_end):
                hard_violations.append(
                    HardViolation(
                        block_index=i,
                        constraint="gcal_overlap",
                        detail=(
                            f"Block {block.starts_at}-{block.ends_at} overlaps "
                            f"GCal event at {gcal_start // 60:02d}:{gcal_start % 60:02d}"
                            f"-{gcal_end // 60:02d}:{gcal_end % 60:02d}"
                        ),
                    )
                )

        # (b) Mutual overlap check with other proposed blocks
        for j in range(i + 1, len(proposed.blocks)):
            other_start, other_end = block_ranges[j]
            if _ranges_overlap(block_start, block_end, other_start, other_end):
                # Allow parallel tasks: blocks that share at least one task_id
                shared_tasks = set(block.task_ids) & set(proposed.blocks[j].task_ids)
                if not shared_tasks:
                    hard_violations.append(
                        HardViolation(
                            block_index=i,
                            constraint="block_overlap",
                            detail=(
                                f"Block {block.starts_at}-{block.ends_at} overlaps "
                                f"block {proposed.blocks[j].starts_at}-{proposed.blocks[j].ends_at}"
                            ),
                        )
                    )

    # (d) Hard guideline checks + soft warnings
    for guideline in guidelines:
        if guideline.kind != "rule" or not guideline.dow_applies_today:
            continue
        if guideline.rule is None:
            continue

        rule_type = guideline.rule.type

        for i, block in enumerate(proposed.blocks):
            block_start, block_end = block_ranges[i]
            violation_detail = _check_guideline_rule(
                rule_type,
                guideline.rule.start_time,
                guideline.rule.end_time,
                block_start,
                block_end,
                block,
            )
            if violation_detail:
                if guideline.is_hard:
                    hard_violations.append(
                        HardViolation(
                            block_index=i,
                            constraint="hard_guideline",
                            detail=violation_detail,
                        )
                    )
                else:
                    soft_warnings.append(
                        SoftWarning(
                            block_index=i,
                            guideline_id=guideline.guideline_id,
                            detail=violation_detail,
                        )
                    )

    return ValidationResult(
        is_valid=len(hard_violations) == 0,
        hard_violations=hard_violations,
        soft_warnings=soft_warnings,
    )


def _check_guideline_rule(
    rule_type: str,
    start_time: str | None,
    end_time: str | None,
    block_start: int,
    block_end: int,
    block: object,
) -> str | None:
    """Check if a proposed block violates a guideline rule.

    Returns violation detail string or None if no violation.
    """
    if rule_type == "no_meetings_before":
        boundary_str = end_time or start_time
        if not boundary_str:
            return None
        boundary_min = _time_to_minutes(boundary_str)
        if block_start < boundary_min:
            start_str = f"{block_start // 60:02d}:{block_start % 60:02d}"
            return f"Block starts at {start_str} which is before {boundary_str}"

    elif rule_type == "no_meetings_after":
        boundary_str = start_time or end_time
        if not boundary_str:
            return None
        boundary_min = _time_to_minutes(boundary_str)
        if block_start >= boundary_min:
            start_str = f"{block_start // 60:02d}:{block_start % 60:02d}"
            return f"Block starts at {start_str} which is at/after {boundary_str}"

    elif rule_type == "protect_block":
        if not start_time or not end_time:
            return None
        protect_start = _time_to_minutes(start_time)
        protect_end = _time_to_minutes(end_time)
        if _ranges_overlap(block_start, block_end, protect_start, protect_end):
            return f"Block overlaps protected window {start_time}-{end_time}"

    return None
