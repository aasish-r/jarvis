"""Pure weekly-structure arithmetic for the timetable domain (#195).

A declared timetable is a set of recurring windows stored as local wall clock
(``start_time`` + a Mon-first ``MTWTFSS`` weekday mask). This module turns them
into concrete intervals for a local day, validates that the structure is
coherent, and computes the day's free intervals by subtracting everything that
already claims time.

No database and no clock reads: the caller passes the zone and the day, so the
rules are unit-testable and DST/travel are handled by converting the local
wall-clock per day instead of doing arithmetic on stored offsets.

The weekday-mask convention is the planner's (``MTWTFSS``, ``-`` = off); see
``app.domains.planner.recurrence``. It is re-implemented here (rather than
imported) so the pure module stays import-light; a parity test pins the two.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from typing import Literal
from zoneinfo import ZoneInfo

WEEKDAY_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MASK_CHARS = "MTWTFSS"
ALL_WEEKDAYS_MASK = MASK_CHARS
MINUTES_PER_DAY = 24 * 60

# A gap shorter than this cannot be offered as free time. v1 floor; #197 may
# replace it with per-behaviour-kind minimums.
MIN_FREE_BLOCK_MINUTES = 10

# Guardrail for a pathological correction payload.
MAX_WINDOWS = 64

# Default range for the free-block read; the coach asks about a week at a time.
DEFAULT_FREE_DAYS = 7
MAX_FREE_DAYS = 31

# A timetable exception is a dated range, not a second timetable: two months is
# the longest honest "my week looks different" claim, and anything longer should
# be a correction of the structure itself (#196).
EXCEPTION_KINDS: tuple[str, ...] = ("holiday", "travel", "sick", "other")
MAX_EXCEPTION_DAYS = 60

# Any Monday works for overlap validation: only the weekday cycle matters.
_REFERENCE_MONDAY = date(2026, 1, 5)


class WindowKind(StrEnum):
    """What a declared window is for. Order is presentation order, not priority."""

    sleep = "sleep"
    work = "work"
    focus = "focus"
    life = "life"
    play = "play"


class WindowSource(StrEnum):
    """Who chose the window: the user, or the #194 sleep inference (draft only)."""

    declared = "declared"
    inferred = "inferred"


WINDOW_KINDS: tuple[str, ...] = tuple(kind.value for kind in WindowKind)
WINDOW_SOURCES: tuple[str, ...] = tuple(source.value for source in WindowSource)

FreeDayStatus = Literal["ok", "not_configured", "calendar_unknown", "calendar_stale"]


@dataclass(frozen=True)
class WindowSpec:
    """A window in storage shape, ready for pure arithmetic."""

    kind: str
    weekdays: str
    start_time: time
    duration_minutes: int


@dataclass(frozen=True)
class FreeInterval:
    """A half-open interval; tz-aware UTC unless a caller says otherwise."""

    starts_at: datetime
    ends_at: datetime

    @property
    def minutes(self) -> int:
        return int((self.ends_at - self.starts_at).total_seconds() // 60)


# --- Weekday mask ------------------------------------------------------------


def mask_from_weekdays(weekdays: Iterable[int]) -> str:
    """The ``MTWTFSS`` mask for weekday indexes (0=Mon)."""
    selected = set(weekdays)
    return "".join(MASK_CHARS[index] if index in selected else "-" for index in range(7))


def weekdays_from_mask(mask: str) -> tuple[int, ...]:
    """The weekday indexes (0=Mon) a ``MTWTFSS`` mask turns on."""
    return tuple(index for index, char in enumerate(mask) if char != "-")


def mask_covers(mask: str, weekday: int) -> bool:
    """True when ``weekday`` (0=Mon) is on in ``mask``."""
    return 0 <= weekday < 7 and weekday < len(mask) and mask[weekday] != "-"


def mask_is_valid(mask: str) -> bool:
    """A mask must be exactly the 7-slot convention with at least one weekday."""
    return (
        len(mask) == 7
        and all(char in "-" + MASK_CHARS for char in mask)
        and bool(weekdays_from_mask(mask))
    )


# --- Validation --------------------------------------------------------------


def validate_windows(specs: Sequence[WindowSpec]) -> None:
    """Reject an incoherent declared timetable with a user-fixable message.

    Windows of the *same kind* may not overlap: "two sleep windows that both
    cover 23:00" is ambiguous about what the user decided. Overlaps across kinds
    are allowed because they are structure layers — "work 09:00–17:00" with
    "focus 10:00–12:00" inside it is the intended shape, and the free-block
    arithmetic unions them. Spill from a cross-midnight window is checked against
    the following weekday too.
    """
    if not specs:
        raise ValueError("a timetable correction must contain at least one window")
    if len(specs) > MAX_WINDOWS:
        raise ValueError(f"a timetable correction may contain at most {MAX_WINDOWS} windows")
    for spec in specs:
        if spec.kind not in WINDOW_KINDS:
            raise ValueError(f"unknown window kind {spec.kind!r}")
        if not mask_is_valid(spec.weekdays):
            raise ValueError("a window must have at least one valid weekday")
        if spec.start_time.second or spec.start_time.microsecond:
            raise ValueError("window start_time must be minute precision")
        if not 1 <= spec.duration_minutes <= MINUTES_PER_DAY:
            raise ValueError("window duration_minutes must be between 1 and 1440")
    for weekday in range(7):
        day = _REFERENCE_MONDAY + timedelta(days=weekday)
        intervals_by_kind: dict[str, list[tuple[int, int]]] = {}
        for kind in WINDOW_KINDS:
            kind_specs = [spec for spec in specs if spec.kind == kind]
            if kind_specs:
                intervals_by_kind[kind] = sorted(_minute_intervals_on_day(kind_specs, day))
        for kind, intervals in intervals_by_kind.items():
            for (_, end), (next_start, _next_end) in zip(intervals, intervals[1:], strict=False):
                if next_start < end:
                    raise ValueError(f"two {kind} windows overlap on {WEEKDAY_LABELS[weekday]}")


def _minute_intervals_on_day(
    specs: Sequence[WindowSpec], local_date: date
) -> list[tuple[int, int]]:
    """Windows claiming time on ``local_date`` as minutes from its midnight."""
    intervals: list[tuple[int, int]] = []
    previous_day = local_date - timedelta(days=1)
    for spec in specs:
        for anchor in (previous_day, local_date):
            if not mask_covers(spec.weekdays, anchor.weekday()):
                continue
            base = -MINUTES_PER_DAY if anchor == previous_day else 0
            start = spec.start_time.hour * 60 + spec.start_time.minute + base
            intervals.append((start, start + spec.duration_minutes))
    return intervals


# --- Exceptions --------------------------------------------------------------


def exception_days(starts_on: date, ends_on: date) -> int:
    """Inclusive length of an exception range (a one-day exception is 1)."""
    return (ends_on - starts_on).days + 1


def validate_exception_range(starts_on: date, ends_on: date, kind: str) -> None:
    """Reject an exception a user could not have meant.

    Inclusive dates mean ``ends_on == starts_on`` is a single day; a backwards
    range and a range longer than ``MAX_EXCEPTION_DAYS`` are refused rather than
    silently normalized, because the user should see what they asked for.
    """
    if kind not in EXCEPTION_KINDS:
        raise ValueError(f"unknown exception kind {kind!r}")
    if ends_on < starts_on:
        raise ValueError("exception ends_on must not be before starts_on")
    if exception_days(starts_on, ends_on) > MAX_EXCEPTION_DAYS:
        raise ValueError(
            f"a timetable exception may span at most {MAX_EXCEPTION_DAYS} days; "
            "change the timetable itself for a longer period"
        )


def ranges_overlap(
    first_start: date, first_end: date, second_start: date, second_end: date
) -> bool:
    """True when two inclusive date ranges share at least one day."""
    return first_start <= second_end and second_start <= first_end


# --- Concrete intervals ------------------------------------------------------


def local_day_bounds_utc(tz: ZoneInfo, local_date: date) -> tuple[datetime, datetime]:
    """Half-open UTC bounds of a local day (DST-safe, per ADR-0008)."""
    start = datetime.combine(local_date, time(0, 0), tzinfo=tz)
    end = datetime.combine(local_date + timedelta(days=1), time(0, 0), tzinfo=tz)
    return start.astimezone(UTC), end.astimezone(UTC)


def declared_busy_intervals(
    specs: Sequence[WindowSpec], local_date: date, tz: ZoneInfo
) -> list[FreeInterval]:
    """The declared windows claiming time on a local day, clipped to that day.

    Includes the previous day's cross-midnight spill (a Mon 22:00 + 9h sleep
    window claims Tue 00:00–07:00).
    """
    day_start, day_end = local_day_bounds_utc(tz, local_date)
    intervals: list[FreeInterval] = []
    for spec in specs:
        for anchor in (local_date - timedelta(days=1), local_date):
            if not mask_covers(spec.weekdays, anchor.weekday()):
                continue
            start = datetime.combine(anchor, spec.start_time, tzinfo=tz)
            end = start + timedelta(minutes=spec.duration_minutes)
            clipped = _clip(
                FreeInterval(start.astimezone(UTC), end.astimezone(UTC)), day_start, day_end
            )
            if clipped is not None:
                intervals.append(clipped)
    return intervals


def _clip(interval: FreeInterval, day_start: datetime, day_end: datetime) -> FreeInterval | None:
    start = max(interval.starts_at, day_start)
    end = min(interval.ends_at, day_end)
    return FreeInterval(start, end) if start < end else None


def merge_intervals(intervals: Iterable[FreeInterval]) -> list[FreeInterval]:
    """Union of intervals: sorted, adjacent/overlapping spans merged."""
    ordered = sorted(
        (interval for interval in intervals if interval.ends_at > interval.starts_at),
        key=lambda interval: (interval.starts_at, interval.ends_at),
    )
    merged: list[FreeInterval] = []
    for interval in ordered:
        previous = merged[-1] if merged else None
        if previous is not None and interval.starts_at <= previous.ends_at:
            merged[-1] = FreeInterval(previous.starts_at, max(previous.ends_at, interval.ends_at))
        else:
            merged.append(interval)
    return merged


def free_intervals(
    day_start: datetime,
    day_end: datetime,
    busy: Iterable[FreeInterval],
    *,
    min_minutes: int = MIN_FREE_BLOCK_MINUTES,
) -> list[FreeInterval]:
    """The complement of ``busy`` inside ``[day_start, day_end)``, floored at a minimum."""
    covered = merge_intervals(
        clipped for interval in busy if (clipped := _clip(interval, day_start, day_end))
    )
    free: list[FreeInterval] = []
    cursor = day_start
    for interval in covered:
        if interval.starts_at > cursor:
            gap = FreeInterval(cursor, interval.starts_at)
            if gap.minutes >= min_minutes:
                free.append(gap)
        cursor = max(cursor, interval.ends_at)
        if cursor >= day_end:
            break
    if cursor < day_end:
        gap = FreeInterval(cursor, day_end)
        if gap.minutes >= min_minutes:
            free.append(gap)
    return free


def weekday_label(weekday: int) -> str:
    return WEEKDAY_LABELS[weekday]


def weekday_summary(mask: str) -> str:
    """A short human label for a mask: 'every day', 'weekdays', or 'Mon, Wed'."""
    weekdays = weekdays_from_mask(mask)
    if weekdays == tuple(range(7)):
        return "every day"
    if weekdays == (0, 1, 2, 3, 4):
        return "weekdays"
    return ", ".join(WEEKDAY_LABELS[weekday] for weekday in weekdays)


__all__ = [
    "ALL_WEEKDAYS_MASK",
    "DEFAULT_FREE_DAYS",
    "EXCEPTION_KINDS",
    "MAX_EXCEPTION_DAYS",
    "MAX_FREE_DAYS",
    "MAX_WINDOWS",
    "MIN_FREE_BLOCK_MINUTES",
    "MINUTES_PER_DAY",
    "WEEKDAY_LABELS",
    "WINDOW_KINDS",
    "WINDOW_SOURCES",
    "FreeDayStatus",
    "FreeInterval",
    "WindowKind",
    "WindowSource",
    "WindowSpec",
    "declared_busy_intervals",
    "exception_days",
    "free_intervals",
    "local_day_bounds_utc",
    "mask_covers",
    "mask_from_weekdays",
    "mask_is_valid",
    "merge_intervals",
    "ranges_overlap",
    "validate_exception_range",
    "validate_windows",
    "weekday_label",
    "weekday_summary",
    "weekdays_from_mask",
]
