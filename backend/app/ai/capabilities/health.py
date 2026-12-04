"""The owner's own Whole Health record: one read, one write (T3/#302, #555 T10).

The user sees their health issues in the UI; the Assistant could not answer "how
are my health issues?". This Capability reads the owner's own open issues and
their occurrences in the trailing 30 days through the domain's
``owner_summary``. It is deliberately **owner-only**: no shared-profile access
grant, consent path or ``resolve_health_profile`` is consulted, and the summary
never restates medically sensitive note/excerpt fields — only that an issue is
open and when it occurred.

``health.log_episode`` (#555, ADR-0062) is the Assistant's one health write: it
records an episode on the chatting user's own record through the domain's
quick-add path, so matching, auto-merge and the review candidate stay the
domain's. Edit, delete and merge stay on the Health page.
"""

from __future__ import annotations

from datetime import date as DateType
from typing import Literal

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    UndoSpec,
    typed_runner,
)
from app.domains.health import service as health_service
from app.domains.health.schemas import HealthOccurrenceCreate

#: Occurrences older than this are outside the "how are my issues lately" read.
RECENT_WINDOW_DAYS = 30


class HealthSummaryInput(BaseModel):
    """No arguments: the user's own open issues in the trailing 30 days."""


class HealthOccurrenceRead(BaseModel):
    start_date: DateType
    end_date: DateType | None = None
    severity: int | None = None


class HealthIssueRead(BaseModel):
    name: str
    domain: str
    category: str
    status: str
    occurrence_count: int
    recent_occurrences: list[HealthOccurrenceRead]


class HealthSummaryOutput(BaseModel):
    window_days: int
    open_issue_count: int
    issues: list[HealthIssueRead]
    text: str


def _issue_line(issue: HealthIssueRead) -> str:
    line = (
        f"- {issue.name} ({issue.domain}, {issue.status}) — "
        f"{issue.occurrence_count} occurrence"
        f"{'s' if issue.occurrence_count != 1 else ''} in the last 30 days"
    )
    latest = issue.recent_occurrences[0] if issue.recent_occurrences else None
    if latest is not None:
        line += f"; most recent {latest.start_date.isoformat()}"
        if latest.severity is not None:
            line += f" (severity {latest.severity}/10)"
    return line


@typed_runner(HealthSummaryInput)
async def _run_summary(context: CapabilityContext, params: HealthSummaryInput) -> CapabilityResult:
    summary = await health_service.owner_summary(
        context.db,
        context.user_id,
        as_of=context.today,
        window_days=RECENT_WINDOW_DAYS,
    )
    issues = [
        HealthIssueRead(
            name=read.name,
            domain=read.domain,
            category=read.category,
            status=read.status,
            occurrence_count=len(read.occurrences),
            recent_occurrences=[
                HealthOccurrenceRead(
                    start_date=occurrence.start_date,
                    end_date=occurrence.end_date,
                    severity=occurrence.severity,
                )
                for occurrence in read.occurrences
            ],
        )
        for read in summary.issues
    ]
    if issues:
        text = f"{len(issues)} open health issue{'s' if len(issues) != 1 else ''}:\n\n" + "\n".join(
            _issue_line(issue) for issue in issues
        )
    else:
        text = "No open health issues, and no occurrences in the last 30 days."
    output = HealthSummaryOutput(
        window_days=summary.window_days,
        open_issue_count=len(issues),
        issues=issues,
        text=text,
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


health_summary_capability = Capability(
    name="health.summary",
    memory_domain="health",
    # The answer is this read's prose, not a write: its figures are not claims.
    reports=True,
    description=(
        "Read the owner's own open health issues and their occurrences in the "
        "last 30 days (titles, dates, severity). Never shared profiles. Read-only; "
        "never restates medical notes."
    ),
    input_schema=HealthSummaryInput,
    output_schema=HealthSummaryOutput,
    permission_scope=PermissionScope.read,
    run=_run_summary,
)


class LogEpisodeInput(BaseModel):
    condition: str = Field(min_length=1)
    domain: Literal["physical", "mental"]
    date: DateType | None = None
    severity: int | None = Field(default=None, ge=1, le=10)
    note: str | None = None
    issue_id: str | None = None
    merge_resolution: Literal["separate"] | None = None


class LogEpisodeCandidate(BaseModel):
    issue_id: str
    name: str


class LogEpisodeOutput(BaseModel):
    recorded: bool
    condition: str | None = None
    date: str
    occurrence_id: str | None = None
    created_condition: bool = False
    candidate: LogEpisodeCandidate | None = None
    summary: str


@typed_runner(LogEpisodeInput)
async def _run_log_episode(context: CapabilityContext, params: LogEpisodeInput) -> CapabilityResult:
    day = params.date or context.today
    domain = params.domain
    if params.issue_id:
        # Answering a review: the named condition decides the domain, not a guess.
        try:
            issue = await health_service.get_issue(context.db, context.user_id, params.issue_id)
        except LookupError as exc:
            raise ValueError("That condition is not on your health record.") from exc
        domain = issue.domain
    payload = HealthOccurrenceCreate(
        domain=domain,
        issue_id=params.issue_id,
        issue_name=None if params.issue_id else params.condition,
        start_date=day,
        severity=params.severity,
        note=params.note,
        merge_resolution=params.merge_resolution,
    )
    try:
        # Owner-only (AC26): the chatting user is both owner and actor.
        logged = await health_service.log_owner_episode(context.db, context.user_id, payload)
    except LookupError as exc:
        raise ValueError("That condition is not on your health record.") from exc
    if logged.review_candidate is not None:
        candidate = logged.review_candidate
        output = LogEpisodeOutput(
            recorded=False,
            date=day.isoformat(),
            candidate=LogEpisodeCandidate(issue_id=candidate.id, name=candidate.display_name),
            summary=(
                f"Nothing recorded yet. '{params.condition}' is close to "
                f"'{candidate.display_name}'. Ask whether it is that condition "
                f"(call again with issue_id) or a new one (merge_resolution 'separate')."
            ),
        )
        return CapabilityResult(output=output.model_dump(mode="json"))
    name = logged.issue.display_name
    output = LogEpisodeOutput(
        recorded=True,
        condition=name,
        date=day.isoformat(),
        occurrence_id=logged.occurrence.id,
        created_condition=logged.created_issue_id is not None and logged.merge_id is None,
        summary=f"Logged an episode of {name} on {day.isoformat()}",
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        undo=UndoSpec(
            capability="health.undo_episode",
            params={
                "occurrence_id": logged.occurrence.id,
                "created_issue_id": logged.created_issue_id,
                "merge_id": logged.merge_id,
                "condition": name,
            },
        ),
    )


log_episode_capability = Capability(
    name="health.log_episode",
    label="Log episode",
    day_param="date",
    description=(
        "Log a symptom episode on the user's own health condition (created if new). "
        "issue_id/merge_resolution only answer a review. Applies immediately; undoable."
    ),
    input_schema=LogEpisodeInput,
    output_schema=LogEpisodeOutput,
    permission_scope=PermissionScope.write,
    run=_run_log_episode,
)


class UndoEpisodeInput(BaseModel):
    occurrence_id: str
    created_issue_id: str | None = None
    merge_id: str | None = None
    condition: str | None = None


class UndoEpisodeOutput(BaseModel):
    occurrence_id: str
    undone: bool


@typed_runner(UndoEpisodeInput)
async def _run_undo_episode(
    context: CapabilityContext, params: UndoEpisodeInput
) -> CapabilityResult:
    undone = await health_service.undo_owner_episode(
        context.db,
        context.user_id,
        occurrence_id=params.occurrence_id,
        created_issue_id=params.created_issue_id,
        merge_id=params.merge_id,
    )
    return CapabilityResult(
        output=UndoEpisodeOutput(occurrence_id=params.occurrence_id, undone=undone).model_dump()
    )


# Internal inverse of `health.log_episode`, referenced only by its UndoSpec.
undo_episode_capability = Capability(
    name="health.undo_episode",
    description=(
        "Internal: delete an episode health.log_episode recorded, and the condition "
        "it created when nothing else uses it. Never called directly."
    ),
    input_schema=UndoEpisodeInput,
    output_schema=UndoEpisodeOutput,
    permission_scope=PermissionScope.write,
    run=_run_undo_episode,
    hidden=True,
)
