"""Deterministic validator for AI-proposed day plans (D-06, PITFALLS #3).

Pure function module — no DB calls. Receives pre-fetched data from compute_day
and checks hard constraints: GCal overlaps, block mutual overlaps (except
parallel tasks), and day boundary violations.

Public API:
    validate_proposed_plan(proposed, gcal_events, day_start_time, day_end_time) -> ValidationResult
"""

from __future__ import annotations

import re

from pydantic import BaseModel

from app.ai.schemas import ProposedDayPlan


class HardViolation(BaseModel):
    block_index: int
    constraint: str  # "gcal_overlap" | "block_overlap" | "day_boundary"
    detail: str


class SoftWarning(BaseModel):
    block_index: int
    guideline_id: str
    detail: str


class ValidationResult(BaseModel):
    is_valid: bool
    hard_violations: list[HardViolation] = []
    soft_warnings: list[SoftWarning] = []


def parse_work_duration_target(text: str) -> int | None:
    """Return a work-duration target in minutes from a text-first guideline."""
    match = re.search(
        r"\b(\d+(?:\.\d+)?)\s*(hours?|hrs?|hr|minutes?|mins?|min)\s+(?:on\s+|of\s+)?work\b",
        text,
        re.IGNORECASE,
    )
    if not match:
        return None
    amount = float(match.group(1))
    unit = match.group(2).lower()
    return round(amount * 60) if unit.startswith("h") else round(amount)


def validate_work_duration_guidelines(
    proposed: ProposedDayPlan, guidelines: list[object]
) -> list[SoftWarning]:
    """Warn when proposed work blocks fall short of text-derived work targets."""
    work_minutes = sum(
        max(0, _time_to_minutes(block.ends_at) - _time_to_minutes(block.starts_at))
        for block in proposed.blocks
        if block.life_area == "work"
    )
    warnings: list[SoftWarning] = []
    for guideline in guidelines:
        text = getattr(getattr(guideline, "generic", None), "text", "")
        target = parse_work_duration_target(text)
        if target is None or work_minutes >= target:
            continue
        shortfall = target - work_minutes
        target_label = f"{target // 60}-hour" if target % 60 == 0 else f"{target}-minute"
        warnings.append(
            SoftWarning(
                block_index=-1,
                guideline_id=getattr(guideline, "guideline_id", ""),
                detail=(
                    f"{work_minutes} minutes of work planned; {shortfall} minutes short of the "
                    f"{target_label} target."
                ),
            )
        )
    return warnings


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
    day_start_time: str,
    day_end_time: str,
) -> ValidationResult:
    """Validate a proposed day plan against hard constraints (D-06).

    Hard constraints (trigger retry):
      (a) No overlap with GCal events
      (b) No overlap between proposed blocks (unless parallel tasks)
      (c) Blocks fit within day boundaries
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

    return ValidationResult(
        is_valid=len(hard_violations) == 0,
        hard_violations=hard_violations,
        soft_warnings=soft_warnings,
    )
