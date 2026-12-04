import re
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

# --- Linking ---


class LinkCodeResponse(BaseModel):
    code: str
    expires_at: datetime


class ExchangeRequest(BaseModel):
    code: str
    device_name: str = Field(min_length=1, max_length=255)


class ExchangeResponse(BaseModel):
    device_id: str
    token: str


# --- Devices ---


class DeviceResponse(BaseModel):
    id: str
    name: str
    created_at: datetime
    last_seen_at: datetime | None
    revoked_at: datetime | None

    model_config = {"from_attributes": True}


# --- Tracked domains ---


class TrackedDomainResponse(BaseModel):
    id: str
    domain: str | None
    kind: str
    app_package: str | None
    category: str
    enabled: bool
    capture_titles: bool
    #: Pause during focus (#557); category ``professional`` never pauses regardless.
    pause_enabled: bool = True
    created_at: datetime

    model_config = {"from_attributes": True}


class TrackedDomainUpsert(BaseModel):
    domain: str | None = Field(default=None, min_length=1, max_length=255)
    kind: str | None = None
    app_package: str | None = None
    category: str | None = None
    enabled: bool | None = None
    capture_titles: bool | None = None
    #: Turn the focus pause on or off for this item (#557).
    pause_enabled: bool | None = None

    @model_validator(mode="after")
    def require_domain_or_app_package(self) -> "TrackedDomainUpsert":
        has_domain = self.domain is not None
        has_app = self.app_package is not None
        if not has_domain and not has_app:
            raise ValueError("Either 'domain' or 'app_package' must be provided")
        if has_domain and has_app:
            raise ValueError("Provide only one of 'domain' or 'app_package', not both")
        return self


# --- Ingest / config (device-token plane) ---

_APP_PACKAGE_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_.]+$")


class IngestEvent(BaseModel):
    event_type: str
    domain: str | None = None
    title: str | None = None
    app_package: str | None = None
    occurred_at: datetime
    data: dict[str, Any] | None = None

    @field_validator("app_package")
    @classmethod
    def validate_app_package(cls, v: str | None) -> str | None:
        if v is not None:
            if len(v) > 255:
                raise ValueError("app_package must be at most 255 characters")
            if not _APP_PACKAGE_RE.match(v):
                raise ValueError("app_package must match ^[a-zA-Z][a-zA-Z0-9_.]+$")
        return v


class IngestBatch(BaseModel):
    events: list[IngestEvent]
    platform: Literal["web", "android"] | None = None

    @model_validator(mode="after")
    def validate_platform_events(self) -> "IngestBatch":
        platform = self.platform

        if platform == "android":
            for i, event in enumerate(self.events):
                if not event.app_package:
                    raise ValueError(
                        f"events[{i}]: 'app_package' is required when platform='android'"
                    )
                if event.domain is not None:
                    raise ValueError(
                        f"events[{i}]: 'domain' must not be set when platform='android'"
                    )
                if event.title is not None:
                    raise ValueError(
                        f"events[{i}]: 'title' must not be set when platform='android'"
                    )
        else:
            # platform is "web" or None (defaults to web behavior)
            for i, event in enumerate(self.events):
                if not event.domain:
                    raise ValueError(f"events[{i}]: 'domain' is required when platform='web'")

        return self


class IngestResponse(BaseModel):
    accepted: int
    skipped: int


class ConfigResponse(BaseModel):
    tracked_domains: list[str]
    flush_interval_seconds: int = 900
    capture_titles: bool = True
    capture_incognito: bool = False


# --- Summary ---


class SummaryRange(BaseModel):
    start: date
    end: date


class SummaryTotals(BaseModel):
    active_seconds: int
    opens: int
    scroll_bursts: int


class SummaryByDomain(BaseModel):
    domain: str | None = None
    category: str
    platform: str | None = None
    app_package: str | None = None
    active_seconds: int
    opens: int
    scroll_bursts: int


class SummaryByCategory(BaseModel):
    category: str
    active_seconds: int
    opens: int


class SummaryByHour(BaseModel):
    hour: int
    active_seconds: int


class TopDistraction(BaseModel):
    domain: str | None = None
    platform: str | None = None
    app_package: str | None = None
    active_seconds: int
    top_titles: list[str]


class FocusBlockCompliance(BaseModel):
    block_start: datetime
    block_end: datetime
    distraction_seconds: int
    opens_during_block: int
    top_domain: str | None


class SummaryResponse(BaseModel):
    range: SummaryRange
    totals: SummaryTotals
    by_domain: list[SummaryByDomain]
    by_category: list[SummaryByCategory]
    by_hour: list[SummaryByHour]
    top_distractions: list[TopDistraction]
    focus_block_compliance: list[FocusBlockCompliance] = []


class PlannerDayTotals(BaseModel):
    lost_minutes: int
    opens: int


class PlannerDaySegment(BaseModel):
    start: datetime
    end: datetime
    label: str
    opens: int
    active_minutes: int
    category: str
    overlaps_planned_focus: bool


class PlannerDayWellbeing(BaseModel):
    totals: PlannerDayTotals
    segments: list[PlannerDaySegment]
    top_distractions: list[TopDistraction]
    focus_block_compliance: list[FocusBlockCompliance] = []
