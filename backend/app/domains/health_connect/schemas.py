from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

# Canonical Health Connect stage keys, matching #175's on-device vocabulary.
SLEEP_STAGE_KEYS = frozenset({"awake", "sleeping", "light", "deep", "rem", "out_of_bed", "unknown"})
SLEEP_SOURCES = frozenset({"health_connect", "watch", "phone_activity"})
SLEEP_CONFIDENCES = frozenset({"high", "medium", "low"})

# Bounds mirror the device's hard caps (#175) so a pathological device cannot
# grow the server store either. Oversized batches are rejected whole (422).
MAX_SLEEP_SESSIONS = 48
MAX_ACTIVITY_WINDOWS = 96
MAX_SLEEP_WINDOWS = 28
MAX_SESSION_DURATION = timedelta(hours=24)
MAX_WINDOW_DURATION = timedelta(hours=24)
MAX_ACTIVITY_WINDOW_DURATION = timedelta(days=14)
MAX_STAGE_MINUTES = 24 * 60


class PeriodImport(BaseModel):
    source_id: str = Field(min_length=1, max_length=255)
    start_date: date
    end_date: date | None = None
    source_label: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def dates_are_ordered(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("period end_date must not be before start_date")
        return self


class WorkoutImport(BaseModel):
    source_id: str = Field(min_length=1, max_length=255)
    date: date
    start_time: datetime
    end_time: datetime
    workout_type: str = Field(min_length=1, max_length=50)
    calories_burned: float | None = Field(default=None, ge=0, le=10000)
    source_label: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def interval_is_ordered(self):
        if self.end_time <= self.start_time:
            raise ValueError("workout end_time must be after start_time")
        if self.start_time.date() != self.date:
            raise ValueError("workout start_time must match date")
        return self


class DailyActivityImport(BaseModel):
    date: date
    steps: int = Field(ge=0, le=200000)
    active_calories_burned: float | None = Field(default=None, ge=0, le=20000)
    source_label: str | None = Field(default=None, max_length=255)


# --- Device sleep evidence (#194, additive to the #175 payload) --------------


def _clean_stage_minutes(value: dict[str, int] | None) -> dict[str, int] | None:
    """Keep canonical stage keys with sane minute counts; drop unknown stages.

    Unknown keys are dropped rather than rejected so a newer device can add a
    stage without breaking an older server.
    """
    if not value:
        return None
    cleaned: dict[str, int] = {}
    for key, minutes in value.items():
        if key not in SLEEP_STAGE_KEYS:
            continue
        if minutes < 0 or minutes > MAX_STAGE_MINUTES:
            raise ValueError(f"stage_minutes[{key!r}] must be between 0 and {MAX_STAGE_MINUTES}")
        if minutes:
            cleaned[key] = minutes
    return cleaned or None


class _InstantPair(BaseModel):
    """A pair of tz-aware instants; the device sends its local offset."""

    start_time: datetime
    end_time: datetime

    @field_validator("start_time", "end_time")
    @classmethod
    def instants_are_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("sleep evidence instants must be timezone-aware ISO-8601")
        return value


class SleepSessionImport(_InstantPair):
    """A Health Connect sleep-session summary (#175 ``sleep_sessions``)."""

    source_id: str = Field(min_length=1, max_length=255)
    source_label: str | None = Field(default=None, max_length=255)
    stage_minutes: dict[str, int] | None = None

    @field_validator("stage_minutes")
    @classmethod
    def stage_minutes_are_canonical(cls, value: dict[str, int] | None) -> dict[str, int] | None:
        return _clean_stage_minutes(value)

    @model_validator(mode="after")
    def interval_is_ordered(self):
        if self.end_time <= self.start_time:
            raise ValueError("sleep session end_time must be after start_time")
        if self.end_time - self.start_time > MAX_SESSION_DURATION:
            raise ValueError("sleep session longer than 24 hours")
        return self


class ActivityWindowImport(_InstantPair):
    """A merged device activity span (#175 ``activity_windows``)."""

    kind: Literal["active", "inactive"]
    source: Literal["phone_activity"] = "phone_activity"

    @model_validator(mode="after")
    def interval_is_ordered(self):
        if self.end_time <= self.start_time:
            raise ValueError("activity window end_time must be after start_time")
        if self.end_time - self.start_time > MAX_ACTIVITY_WINDOW_DURATION:
            raise ValueError("activity window longer than 14 days")
        return self


class SleepWindowEvidenceImport(BaseModel):
    """The evidence counts attached to a device-derived window."""

    sleep_sessions: int = Field(default=0, ge=0, le=MAX_SLEEP_SESSIONS)
    activity_gap_minutes: int = Field(
        default=0, ge=0, le=MAX_ACTIVITY_WINDOW_DURATION.days * 24 * 60
    )
    stage_minutes: dict[str, int] | None = None

    @field_validator("stage_minutes")
    @classmethod
    def stage_minutes_are_canonical(cls, value: dict[str, int] | None) -> dict[str, int] | None:
        return _clean_stage_minutes(value)


class SleepWindowImport(_InstantPair):
    """A device-derived nightly window (#175 ``sleep_windows``).

    Source and confidence are mandatory on the wire: the server never infers a
    claim without stating where it came from and how strong it is.
    """

    source: Literal["health_connect", "watch", "phone_activity"]
    confidence: Literal["high", "medium", "low"]
    evidence: SleepWindowEvidenceImport = Field(default_factory=SleepWindowEvidenceImport)

    @model_validator(mode="after")
    def interval_is_ordered(self):
        if self.end_time <= self.start_time:
            raise ValueError("sleep window end_time must be after start_time")
        if self.end_time - self.start_time > MAX_WINDOW_DURATION:
            raise ValueError("sleep window longer than 24 hours")
        return self


class HealthConnectSyncRequest(BaseModel):
    cursor: str = Field(min_length=1, max_length=255)
    periods: list[PeriodImport] = Field(default_factory=list)
    workouts: list[WorkoutImport] = Field(default_factory=list)
    daily_activity: list[DailyActivityImport] = Field(default_factory=list)
    # Additive (#194): absent means "this client sent no sleep evidence"; a
    # present list (even empty) replaces that category for the user.
    sleep_sessions: list[SleepSessionImport] | None = Field(
        default=None, max_length=MAX_SLEEP_SESSIONS
    )
    activity_windows: list[ActivityWindowImport] | None = Field(
        default=None, max_length=MAX_ACTIVITY_WINDOWS
    )
    sleep_windows: list[SleepWindowImport] | None = Field(
        default=None, max_length=MAX_SLEEP_WINDOWS
    )

    @model_validator(mode="after")
    def unique_source_ids(self):
        if len({row.source_id for row in self.periods}) != len(self.periods):
            raise ValueError("duplicate period source_id")
        if len({row.source_id for row in self.workouts}) != len(self.workouts):
            raise ValueError("duplicate workout source_id")
        if len({row.date for row in self.daily_activity}) != len(self.daily_activity):
            raise ValueError("duplicate daily activity date")
        sessions = self.sleep_sessions or []
        if len({row.source_id for row in sessions}) != len(sessions):
            raise ValueError("duplicate sleep session source_id")
        windows = self.sleep_windows or []
        window_ids = {(row.start_time, row.end_time, row.source) for row in windows}
        if len(window_ids) != len(windows):
            raise ValueError("duplicate sleep window")
        return self
