"""Deterministic server-side sleep/wake inference (#194).

#175 captures evidence on the phone and uploads a retained snapshot of
*derived* data: Health Connect sleep-session summaries, merged device activity
spans, and device-derived nightly windows. This module is the server's own
inference over that evidence — pure functions, no DB and no clock reads beyond
the ``now`` the caller passes, so the rules are unit-testable and a coach read
never depends on client-side math.

Rules (settled on #194; thresholds mirror #175's shipped constants so the two
implementations agree):

- A **night** ending on local day ``D`` runs ``D-1 20:00 → D 12:00`` in the
  user's profile timezone; only completed nights are inferred, ``DEFAULT_DAYS``
  (14) by default.
- **Health Connect wins over watch, which wins over phone activity**
  (``SOURCE_PRIORITY``). Health Connect windows are derived from session
  summaries (clusters merged on a < 60 min gap); the phone fallback is the
  longest inactive span clipped to the night (≥ 4 h). Device-derived windows are
  used when the summaries they were derived from are not present.
- Confidence is always stated: Health Connect ``high`` (≥ 4 h with stages) /
  ``medium`` (≥ 3 h or stages) / ``low``; phone activity ``medium`` (≥ 6 h
  without a > 15 min active interruption) / ``low``.
- A window is **never emitted without a source and a confidence**, and a night
  with no evidence produces no window — there is no "slept zero" claim.
- Only *signal-eligible* windows may feed the sleep-deviation signal (#198):
  Health Connect/watch evidence at medium-or-better confidence, or a manual
  correction. Phone-activity-only inference is never signal-eligible.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from statistics import median
from zoneinfo import ZoneInfo

# Server-side evidence retention: matches the device's 14-day retained snapshot
# (defence-in-depth; the receiver prunes anything older on every sync).
RETENTION_DAYS = 14

# The inference window: completed local nights ending on each of the last 14
# local dates. Same shape as #175's on-device derivation.
DEFAULT_DAYS = 14

# Night bucket: 20:00 local (D-1) → 12:00 local (D). A night is only inferred
# once its 12:00 end is in the past, so a partial night is never claimed.
NIGHT_START_HOUR = 20
NIGHT_END_HOUR = 12

# Parity with #175 SleepEvidence constants.
MERGE_GAP = timedelta(minutes=60)
MIN_PHONE_SLEEP = timedelta(hours=4)
MEDIUM_PHONE_SLEEP = timedelta(hours=6)
HIGH_HEALTH_CONNECT = timedelta(hours=4)
MEDIUM_HEALTH_CONNECT = timedelta(hours=3)
MAX_ACTIVE_INTERRUPTION = timedelta(minutes=15)
MAX_SLEEP_DURATION = timedelta(hours=24)

# Higher wins. `watch` is reserved: watch sleep data arrives through Health
# Connect today, so a direct watch adapter would be the first producer of it.
SOURCE_PRIORITY: dict[str, int] = {
    "health_connect": 3,
    "watch": 2,
    "phone_activity": 1,
}

CONFIDENCE_ORDER: dict[str, int] = {"high": 3, "medium": 2, "low": 1}

# Confidence floors for the signal layer; `manual` is handled separately because
# a user-stated night needs no evidence quality gate.
ELIGIBLE_SOURCES = frozenset({"health_connect", "watch"})
ELIGIBLE_CONFIDENCES = frozenset({"high", "medium"})


class SleepSource(StrEnum):
    """Where a sleep/wake window came from. Manual is a user-declared override."""

    health_connect = "health_connect"
    watch = "watch"
    phone_activity = "phone_activity"
    manual = "manual"


class SleepConfidence(StrEnum):
    high = "high"
    medium = "medium"
    low = "low"


# --- Evidence value objects (plain rows, caller maps from the DB/request) ----


@dataclass(frozen=True)
class EvidenceSession:
    """A Health Connect sleep-session summary (start/end are tz-aware UTC)."""

    source_id: str
    start: datetime
    end: datetime
    source_label: str | None = None
    stage_minutes: dict[str, int] | None = None


@dataclass(frozen=True)
class ActivityWindow:
    """A merged device activity span; ``kind`` is ``active`` or ``inactive``."""

    start: datetime
    end: datetime
    kind: str


@dataclass(frozen=True)
class DeviceWindow:
    """A nightly window derived on the device (#175), used as a fallback."""

    start: datetime
    end: datetime
    source: SleepSource
    confidence: SleepConfidence
    sleep_sessions: int = 0
    activity_gap_minutes: int = 0
    stage_minutes: dict[str, int] | None = None


@dataclass(frozen=True)
class ManualSleep:
    """A user-declared night from an existing ``SleepLog`` row."""

    local_date: date
    bed_time: time
    wake_time: time


# --- Inference result --------------------------------------------------------


@dataclass(frozen=True)
class SleepEvidence:
    """Why a window exists; always reported beside source + confidence."""

    sleep_sessions: int = 0
    activity_gap_minutes: int = 0
    stage_minutes: dict[str, int] | None = None


@dataclass(frozen=True)
class SleepWindow:
    """One inferred (or manually declared) sleep/wake window.

    ``starts_at``/``ends_at`` are tz-aware in the user's local zone. Only
    ``signal_eligible`` windows may be used to raise a sleep signal; a denied
    window carries ``suppression_reason`` so a consumer can be honest about why
    ("no watch / phone-only evidence") instead of guessing.
    """

    starts_at: datetime
    ends_at: datetime
    source: SleepSource
    confidence: SleepConfidence
    evidence: SleepEvidence = SleepEvidence()
    signal_eligible: bool = False
    suppression_reason: str | None = None


@dataclass(frozen=True)
class NightWindow:
    """A completed local night bucket (the unit of inference)."""

    local_date: date
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True)
class SleepNight:
    """One night's inference, including the manual override if there is one.

    ``inferred`` is retained when a manual correction overrides it so the coach
    can see what the evidence said and what the user declared; ``resolved`` is
    always the value a consumer should use (manual wins).
    """

    local_date: date
    inferred: SleepWindow | None = None
    manual: SleepWindow | None = None
    resolved: SleepWindow | None = None
    is_manual_override: bool = False


@dataclass(frozen=True)
class UsualSleepWindow:
    """The inferred usual sleep window that seeds the timetable (#195)."""

    bed_time: time
    wake_time: time
    typical_duration_minutes: int
    nights_used: int
    confidence: SleepConfidence
    source_mix: dict[str, int]


@dataclass(frozen=True)
class SleepInference:
    """The coach-facing sleep picture for the last ``days`` completed nights."""

    nights: tuple[SleepNight, ...]
    usual_window: UsualSleepWindow | None
    nights_with_evidence: int
    nights_total: int
    timezone: str


# --- Nights ------------------------------------------------------------------


def completed_nights(now: datetime, tz: ZoneInfo, days: int = DEFAULT_DAYS) -> list[NightWindow]:
    """Completed night buckets ending on each of the last ``days`` local dates.

    Oldest first. ``now`` must be timezone-aware (UTC is what callers pass); the
    user's local clock decides which day a night belongs to (Ruling 12).
    """
    if days <= 0:
        return []
    local_now = now.astimezone(tz)
    nights: list[NightWindow] = []
    day = local_now.date()
    while len(nights) < days:
        start = datetime.combine(day - timedelta(days=1), time(NIGHT_START_HOUR), tzinfo=tz)
        end = datetime.combine(day, time(NIGHT_END_HOUR), tzinfo=tz)
        if end <= local_now:
            nights.append(NightWindow(local_date=day, starts_at=start, ends_at=end))
        day -= timedelta(days=1)
    nights.reverse()
    return nights


def _best_night(
    start: datetime, end: datetime, nights: Sequence[NightWindow]
) -> NightWindow | None:
    """The night a session/window belongs to (largest overlap), or ``None``."""
    best: NightWindow | None = None
    best_overlap = timedelta(0)
    for night in nights:
        overlap = _overlap(start, end, night.starts_at, night.ends_at)
        if overlap > best_overlap:
            best, best_overlap = night, overlap
    return best


def _overlap(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> timedelta:
    return max(timedelta(0), min(a_end, b_end) - max(a_start, b_start))


# --- Inference entry point ---------------------------------------------------


def infer_sleep(
    now: datetime,
    tz: ZoneInfo,
    *,
    sessions: Sequence[EvidenceSession] = (),
    activity_windows: Sequence[ActivityWindow] = (),
    device_windows: Sequence[DeviceWindow] = (),
    manual: Sequence[ManualSleep] = (),
    days: int = DEFAULT_DAYS,
) -> SleepInference:
    """Infer one resolved sleep/wake window per completed night.

    Deterministic and clock-free: the same evidence and ``now`` always produce
    the same result. Device windows only fill a gap the summaries cannot (for
    example when the phone pruned sessions but kept windows).
    """
    nights = completed_nights(now, tz, days)
    if not nights:
        return SleepInference(
            nights=(),
            usual_window=None,
            nights_with_evidence=0,
            nights_total=0,
            timezone=str(tz),
        )

    sessions_by_night = {night.local_date: [] for night in nights}
    for session in sessions:
        night = _best_night(session.start, session.end, nights)
        if night is not None:
            sessions_by_night[night.local_date].append(session)

    activity_by_night = {night.local_date: [] for night in nights}
    for window in activity_windows:
        night = _best_night(window.start, window.end, nights)
        if night is not None:
            activity_by_night[night.local_date].append(window)

    device_by_night = {night.local_date: [] for night in nights}
    for window in device_windows:
        night = _best_night(window.start, window.end, nights)
        if night is not None:
            device_by_night[night.local_date].append(window)

    manual_by_date = {entry.local_date: entry for entry in manual}

    inferred_nights: list[SleepNight] = []
    for night in nights:
        inferred = _infer_night(
            night,
            tz,
            sessions_by_night[night.local_date],
            activity_by_night[night.local_date],
            device_by_night[night.local_date],
        )
        manual_window = manual_sleep_window(manual_by_date.get(night.local_date), tz)
        resolved = manual_window if manual_window is not None else inferred
        inferred_nights.append(
            SleepNight(
                local_date=night.local_date,
                inferred=inferred,
                manual=manual_window,
                resolved=resolved,
                is_manual_override=manual_window is not None,
            )
        )

    return SleepInference(
        nights=tuple(inferred_nights),
        usual_window=usual_sleep_window(inferred_nights),
        nights_with_evidence=sum(1 for night in inferred_nights if night.inferred is not None),
        nights_total=len(inferred_nights),
        timezone=str(tz),
    )


def _infer_night(
    night: NightWindow,
    tz: ZoneInfo,
    sessions: Sequence[EvidenceSession],
    activity: Sequence[ActivityWindow],
    device_windows: Sequence[DeviceWindow],
) -> SleepWindow | None:
    candidates: list[SleepWindow] = []

    health_connect = _health_connect_window(sessions, tz)
    if health_connect is not None:
        candidates.append(health_connect)
    else:
        candidates.extend(_device_candidates(device_windows, SleepSource.health_connect, tz))

    # The watch tier is reserved for a future direct watch adapter; a device
    # window with this source is accepted and ranked between HC and phone.
    candidates.extend(_device_candidates(device_windows, SleepSource.watch, tz))

    phone = _phone_activity_window(night, activity)
    if phone is not None:
        candidates.append(phone)
    else:
        candidates.extend(_device_candidates(device_windows, SleepSource.phone_activity, tz))

    if not candidates:
        return None
    return max(candidates, key=_candidate_key)


def _candidate_key(window: SleepWindow) -> tuple[int, int, float, float]:
    """Source priority, then confidence, then longer window, then earlier start."""
    return (
        SOURCE_PRIORITY.get(str(window.source), 0),
        CONFIDENCE_ORDER.get(str(window.confidence), 0),
        (window.ends_at - window.starts_at).total_seconds(),
        -window.starts_at.timestamp(),
    )


def _health_connect_window(sessions: Sequence[EvidenceSession], tz: ZoneInfo) -> SleepWindow | None:
    if not sessions:
        return None
    ordered = sorted(sessions, key=lambda session: session.start)
    clusters: list[list[EvidenceSession]] = []
    for session in ordered:
        if clusters and session.start - clusters[-1][-1].end < MERGE_GAP:
            clusters[-1].append(session)
        else:
            clusters.append([session])
    best = max(
        clusters,
        key=lambda cluster: sum(
            (session.end - session.start).total_seconds() for session in cluster
        ),
    )
    start = min(session.start for session in best)
    end = max(session.end for session in best)
    duration = end - start
    stages = _merge_stages(best)
    confidence = _health_connect_confidence(duration, stages)
    window = SleepWindow(
        starts_at=start.astimezone(tz),
        ends_at=end.astimezone(tz),
        source=SleepSource.health_connect,
        confidence=confidence,
        evidence=SleepEvidence(
            sleep_sessions=len(best),
            activity_gap_minutes=0,
            stage_minutes=stages or None,
        ),
    )
    return _gated(window)


def _health_connect_confidence(duration: timedelta, stages: dict[str, int]) -> SleepConfidence:
    if duration >= HIGH_HEALTH_CONNECT and stages:
        return SleepConfidence.high
    if duration >= MEDIUM_HEALTH_CONNECT or stages:
        return SleepConfidence.medium
    return SleepConfidence.low


def _phone_activity_window(
    night: NightWindow, activity: Sequence[ActivityWindow]
) -> SleepWindow | None:
    best: tuple[ActivityWindow, datetime, datetime] | None = None
    for window in activity:
        if window.kind != "inactive":
            continue
        start = max(window.start, night.starts_at)
        end = min(window.end, night.ends_at)
        if end - start < MIN_PHONE_SLEEP:
            continue
        if best is None or (end - start) > (best[2] - best[1]):
            best = (window, start, end)
    if best is None:
        return None
    _, start, end = best
    interrupted = any(
        window.kind == "active"
        and _overlap(window.start, window.end, start, end) > MAX_ACTIVE_INTERRUPTION
        for window in activity
    )
    duration = end - start
    confidence = (
        SleepConfidence.medium
        if duration >= MEDIUM_PHONE_SLEEP and not interrupted
        else SleepConfidence.low
    )
    window = SleepWindow(
        starts_at=start,
        ends_at=end,
        source=SleepSource.phone_activity,
        confidence=confidence,
        evidence=SleepEvidence(
            sleep_sessions=0,
            activity_gap_minutes=int(round(duration.total_seconds() / 60)),
        ),
    )
    return _gated(window)


def _device_candidates(
    windows: Sequence[DeviceWindow], source: SleepSource, tz: ZoneInfo
) -> list[SleepWindow]:
    candidates: list[SleepWindow] = []
    for window in windows:
        if window.source is not source or window.end <= window.start:
            continue
        candidates.append(
            _gated(
                SleepWindow(
                    starts_at=window.start.astimezone(tz),
                    ends_at=window.end.astimezone(tz),
                    source=window.source,
                    confidence=window.confidence,
                    evidence=SleepEvidence(
                        sleep_sessions=window.sleep_sessions,
                        activity_gap_minutes=window.activity_gap_minutes,
                        stage_minutes=window.stage_minutes or None,
                    ),
                )
            )
        )
    return candidates


def _gated(window: SleepWindow) -> SleepWindow:
    """Attach the signal gate to an inferred window."""
    if str(window.source) not in ELIGIBLE_SOURCES:
        reason = "phone_activity_only"
    elif str(window.confidence) not in ELIGIBLE_CONFIDENCES:
        reason = "low_confidence"
    else:
        reason = None
    return replace(
        window,
        signal_eligible=reason is None,
        suppression_reason=reason,
    )


def _merge_stages(sessions: Sequence[EvidenceSession]) -> dict[str, int]:
    merged: dict[str, int] = {}
    for session in sessions:
        for key, minutes in (session.stage_minutes or {}).items():
            if minutes <= 0:
                continue
            merged[key] = merged.get(key, 0) + minutes
    return dict(sorted(merged.items()))


# --- Manual override ---------------------------------------------------------


def manual_sleep_window(entry: ManualSleep | None, tz: ZoneInfo) -> SleepWindow | None:
    """Turn a user-declared ``SleepLog`` night into an override window.

    ``SleepLog(date=D)`` is the night ending on local day D: a bed time later
    than the wake time belongs to D-1, otherwise the night starts on D (e.g.
    bed 01:00 → wake 08:00). A log without both times, or with no duration, is
    not a usable override.
    """
    if entry is None or entry.bed_time == entry.wake_time:
        return None
    if entry.bed_time > entry.wake_time:
        start = datetime.combine(entry.local_date - timedelta(days=1), entry.bed_time, tzinfo=tz)
        end = datetime.combine(entry.local_date, entry.wake_time, tzinfo=tz)
    else:
        start = datetime.combine(entry.local_date, entry.bed_time, tzinfo=tz)
        end = datetime.combine(entry.local_date, entry.wake_time, tzinfo=tz)
    if end <= start or end - start > MAX_SLEEP_DURATION:
        return None
    return SleepWindow(
        starts_at=start,
        ends_at=end,
        source=SleepSource.manual,
        confidence=SleepConfidence.high,
        evidence=SleepEvidence(),
        signal_eligible=True,
        suppression_reason=None,
    )


# --- Usual sleep window ------------------------------------------------------


def usual_sleep_window(nights: Sequence[SleepNight]) -> UsualSleepWindow | None:
    """Median bed/wake/duration over the signal-eligible resolved nights.

    Manual corrections and inferred Health Connect/watch nights both count;
    phone-only and low-confidence nights do not, so a watchless phone-only user
    gets no "usual sleep window" rather than a fabricated one. Circular median
    handles bed times that wrap past midnight.
    """
    resolved = [
        night.resolved
        for night in nights
        if night.resolved is not None and night.resolved.signal_eligible
    ]
    windows = [window for window in resolved if window is not None]
    if not windows:
        return None

    bed_minutes = [_evening_minutes(window.starts_at) for window in windows]
    bed = int(round(median(bed_minutes))) % (24 * 60)
    wake = int(
        round(median([window.ends_at.hour * 60 + window.ends_at.minute for window in windows]))
    )
    durations = [
        int(round((window.ends_at - window.starts_at).total_seconds() / 60)) for window in windows
    ]
    source_mix = Counter(str(window.source) for window in windows)
    nights_used = len(windows)
    confidence = (
        SleepConfidence.high
        if nights_used >= 7
        else SleepConfidence.medium
        if nights_used >= 4
        else SleepConfidence.low
    )
    return UsualSleepWindow(
        bed_time=time(bed // 60, bed % 60),
        wake_time=time(wake // 60, wake % 60),
        typical_duration_minutes=int(round(median(durations))),
        nights_used=nights_used,
        confidence=confidence,
        source_mix=dict(sorted(source_mix.items())),
    )


def _evening_minutes(moment: datetime) -> int:
    """Minutes from noon, so a 23:30 and a 00:30 bed time lie on one continuum."""
    minutes = moment.hour * 60 + moment.minute
    return minutes + 24 * 60 if minutes < 12 * 60 else minutes


__all__ = [
    "DEFAULT_DAYS",
    "ELIGIBLE_CONFIDENCES",
    "ELIGIBLE_SOURCES",
    "NIGHT_END_HOUR",
    "NIGHT_START_HOUR",
    "RETENTION_DAYS",
    "SOURCE_PRIORITY",
    "ActivityWindow",
    "DeviceWindow",
    "EvidenceSession",
    "ManualSleep",
    "NightWindow",
    "SleepConfidence",
    "SleepEvidence",
    "SleepInference",
    "SleepNight",
    "SleepSource",
    "SleepWindow",
    "UsualSleepWindow",
    "completed_nights",
    "infer_sleep",
    "manual_sleep_window",
    "usual_sleep_window",
]
