from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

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
    domain: str
    category: str
    enabled: bool
    capture_titles: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class TrackedDomainUpsert(BaseModel):
    domain: str = Field(min_length=1, max_length=255)
    category: str | None = None
    enabled: bool | None = None
    capture_titles: bool | None = None


# --- Ingest / config (device-token plane) ---


class IngestEvent(BaseModel):
    event_type: str
    domain: str
    title: str | None = None
    occurred_at: datetime
    data: dict[str, Any] | None = None


class IngestBatch(BaseModel):
    events: list[IngestEvent]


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
    domain: str
    category: str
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
    domain: str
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
