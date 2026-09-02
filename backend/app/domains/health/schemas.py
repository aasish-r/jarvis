from datetime import date, datetime, time
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_serializer,
    model_validator,
)

from app.domains.health.constants import (
    BLEED_FLOWS,
    BRIEF_SCOPES,
    HEALTH_DOMAINS,
    normalize_issue_name,
)

HealthIssueStatus = Literal["open", "resolved"]
VisitBriefScope = Literal["physical", "mental", "combined"]
HealthAccessRole = Literal["viewer", "contributor", "manager"]
PeriodAccessRole = Literal["none", "viewer", "contributor", "manager"]


class HealthRecordAuthor(BaseModel):
    id: str
    name: str

    model_config = ConfigDict(from_attributes=True)


class HealthProfileSummary(BaseModel):
    id: str
    name: str
    role: Literal["owner", "viewer", "contributor", "manager"]
    period_role: PeriodAccessRole = "none"

    model_config = ConfigDict(from_attributes=True)


class HealthAccessResponse(BaseModel):
    id: str
    owner_user_id: str
    member_user_id: str
    owner_name: str
    member_name: str
    role: HealthAccessRole
    period_role: PeriodAccessRole = "none"
    status: Literal["pending", "active"]
    invited_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class HealthOccurrenceFields(BaseModel):
    domain: str
    issue_id: str | None = None
    issue_name: str | None = None
    category: str | None = None
    start_date: date
    end_date: date | None = None
    time_of_day: time | None = None
    duration_text: str | None = None
    severity: int | None = Field(default=None, ge=1, le=10)
    body_area: str | None = None
    impact: str | None = None
    accompanying: str | None = None
    user_context: str | None = None
    things_tried: str | None = None
    reported_response: str | None = None
    note: str | None = None
    attachment_ids: list[str] = Field(default_factory=list)

    @field_validator("domain")
    @classmethod
    def validate_domain(cls, value: str) -> str:
        if value not in HEALTH_DOMAINS:
            raise ValueError("Invalid health domain")
        return value

    @field_validator("issue_name")
    @classmethod
    def validate_issue_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalize_issue_name(value)
        return " ".join(value.split())

    @model_validator(mode="after")
    def validate_health_fields(self) -> "HealthOccurrenceFields":
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        return self


class HealthOccurrenceCreate(HealthOccurrenceFields):
    category: str | None = None
    merge_resolution: Literal["separate"] | None = None

    @model_validator(mode="after")
    def require_issue_reference(self) -> "HealthOccurrenceCreate":
        if self.issue_id is None and self.issue_name is None:
            raise ValueError("Either issue_id or issue_name is required")
        return self


class HealthIssueMatchDecision(BaseModel):
    action: Literal["auto_merge", "review", "separate"]
    candidate_issue_id: str | None = None


class HealthQuickAddExtractionRequest(BaseModel):
    domain: str
    text: str = Field(min_length=1)

    @field_validator("domain")
    @classmethod
    def validate_domain(cls, value: str) -> str:
        if value not in HEALTH_DOMAINS:
            raise ValueError("Invalid health domain")
        return value

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        return " ".join(value.split())


class HealthQuickAddExtraction(BaseModel):
    issue_name: str
    category: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    time_of_day: time | None = None
    duration_text: str | None = None
    severity: int | None = Field(default=None, ge=1, le=10)
    body_area: str | None = None
    impact: str | None = None
    accompanying: str | None = None
    user_context: str | None = None
    things_tried: str | None = None
    reported_response: str | None = None
    note: str | None = None


class HealthOccurrenceUpdate(BaseModel):
    start_date: date | None = None
    end_date: date | None = None
    time_of_day: time | None = None
    duration_text: str | None = None
    severity: int | None = Field(default=None, ge=1, le=10)
    body_area: str | None = None
    impact: str | None = None
    accompanying: str | None = None
    user_context: str | None = None
    things_tried: str | None = None
    reported_response: str | None = None
    note: str | None = None

    @model_validator(mode="after")
    def validate_range(self) -> "HealthOccurrenceUpdate":
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        return self


class HealthAttachmentResponse(BaseModel):
    id: str
    attachment_id: str
    caption: str | None
    body_area_note: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class HealthAttachmentPatch(BaseModel):
    caption: str | None = None
    body_area_note: str | None = None


class HealthOccurrenceResponse(BaseModel):
    id: str
    issue_id: str
    start_date: date
    end_date: date | None
    time_of_day: time | None
    duration_text: str | None
    severity: int | None
    body_area: str | None
    impact: str | None
    accompanying: str | None
    user_context: str | None
    things_tried: str | None
    reported_response: str | None
    note: str | None
    source_type: str | None
    source_journal_id: str | None
    source_suggestion_id: str | None
    source_excerpt: str | None
    recorded_by: HealthRecordAuthor | None = None
    attachments: list[HealthAttachmentResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @model_serializer(mode="wrap")
    def omit_unpopulated_author(self, handler):
        result = handler(self)
        if self.recorded_by is None:
            result.pop("recorded_by", None)
        return result


class HealthIssueResponse(BaseModel):
    id: str
    domain: str
    display_name: str
    normalized_name: str
    primary_category: str
    merged_into_id: str | None
    status: HealthIssueStatus
    resolved_at: date | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class HealthIssuePatch(BaseModel):
    display_name: str | None = None
    primary_category: str | None = None

    @field_validator("display_name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalize_issue_name(value)
        return " ".join(value.split())


class HealthIssueStatusUpdate(BaseModel):
    status: Literal["resolved", "open"]


class HealthTimelineItem(BaseModel):
    item_type: Literal["occurrence"] = "occurrence"
    occurrence_id: str
    issue_id: str
    issue_name: str
    domain: Literal["physical", "mental"]
    start_date: date
    end_date: date | None
    severity: int | None
    context: str | None
    issue_status: HealthIssueStatus
    recorded_by: HealthRecordAuthor | None = None
    cycle_timing: str | None = None

    @model_serializer(mode="wrap")
    def omit_unpopulated_author(self, handler):
        result = handler(self)
        if self.recorded_by is None:
            result.pop("recorded_by", None)
        return result


class HealthPeriodTimelineItem(BaseModel):
    item_type: Literal["period"] = "period"
    period_id: str
    start_date: date
    end_date: date | None
    flow_summary: str | None = None
    recorded_by: HealthRecordAuthor | None = None

    @model_serializer(mode="wrap")
    def omit_unpopulated_author(self, handler):
        result = handler(self)
        if self.recorded_by is None:
            result.pop("recorded_by", None)
        return result


class HealthIssueSummary(HealthIssueResponse):
    first_reported_date: date | None = None
    latest_reported_date: date | None = None
    reported_day_count: int = 0
    observed_runs: list[tuple[date, date]] = Field(default_factory=list)
    period_overlap: "PeriodOverlap | None" = None


class HealthIssueDetail(HealthIssueSummary):
    occurrences: list[HealthOccurrenceResponse] = Field(default_factory=list)


class HealthMergeCandidate(HealthIssueSummary):
    recent_excerpts: list[str] = Field(default_factory=list)


class HealthMergeRequest(BaseModel):
    destination_issue_id: str
    canonical_name: str
    primary_category: str

    @field_validator("canonical_name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        normalize_issue_name(value)
        return " ".join(value.split())


class HealthMergeResponse(BaseModel):
    id: str
    source_issue_id: str
    destination_issue_id: str
    destination_name_before: str
    destination_normalized_name_before: str
    destination_category_before: str
    created_at: datetime
    reversed_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class BleedDayUpsert(BaseModel):
    date: date
    flow: str
    note: str | None = None

    @field_validator("flow")
    @classmethod
    def validate_flow(cls, value: str) -> str:
        if value not in BLEED_FLOWS:
            raise ValueError("Invalid bleed flow")
        return value


class BleedDayResponse(BleedDayUpsert):
    id: str
    recorded_by: HealthRecordAuthor | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PeriodOverlap(BaseModel):
    reported_days: int
    overlap_days: int
    overlap_dates: list[date]


class MenstrualCycleCreate(BaseModel):
    start_date: date


class MenstrualCycleUpdate(BaseModel):
    end_date: date | None = None


class MenstrualCycleResponse(BaseModel):
    id: str
    start_date: date
    end_date: date | None
    recorded_by: HealthRecordAuthor | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CycleContext(BaseModel):
    label: str | None = None
    confidence: Literal["building", "estimated"]
    estimated_next_start: date | None = None


class CycleRangeContext(CycleContext):
    cycles: list[MenstrualCycleResponse] = Field(default_factory=list)


class HealthSuggestionConfirmRequest(HealthOccurrenceCreate):
    start_date: date | None = None
    category: str | None = None


class VisitBriefFields(BaseModel):
    domain: VisitBriefScope
    title: str | None = None
    appointment_date: date | None = None
    date_from: date
    date_to: date
    issue_ids: list[str]
    include_period_overlap: bool = False
    include_interventions: bool = False
    include_excerpts: bool = False
    excerpt_occurrence_ids: list[str] = Field(default_factory=list)
    image_attachment_ids: list[str] = Field(default_factory=list)
    help_note: str | None = None

    @field_validator("domain")
    @classmethod
    def validate_domain(cls, value: VisitBriefScope) -> VisitBriefScope:
        if value not in BRIEF_SCOPES:
            raise ValueError("Invalid health domain")
        return value

    @model_validator(mode="after")
    def validate_range_and_issues(self) -> "VisitBriefFields":
        if not self.issue_ids:
            raise ValueError("At least one issue_id is required")
        if self.date_to < self.date_from:
            raise ValueError("date_to must not be before date_from")
        return self


class VisitBriefCreate(VisitBriefFields):
    pass


class VisitBriefUpdate(BaseModel):
    title: str | None = None
    appointment_date: date | None = None
    date_from: date | None = None
    date_to: date | None = None
    issue_ids: list[str] | None = None
    include_period_overlap: bool | None = None
    include_interventions: bool | None = None
    include_excerpts: bool | None = None
    excerpt_occurrence_ids: list[str] | None = None
    image_attachment_ids: list[str] | None = None
    help_note: str | None = None
    content_text: str | None = None


class VisitBriefResponse(VisitBriefFields):
    id: str
    content_text: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


HealthIssueSummary.model_rebuild()
