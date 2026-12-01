"""Read Capability over the owner's own Whole Health record (T3/#302).

The user sees their health issues in the UI; the Assistant could not answer "how
are my health issues?". This Capability reads the owner's own open issues and
their occurrences in the trailing 30 days through the domain's
``owner_summary``. It is deliberately **owner-only**: no shared-profile access
grant, consent path or ``resolve_health_profile`` is consulted, and the summary
never restates medically sensitive note/excerpt fields — only that an issue is
open and when it occurred.
"""

from __future__ import annotations

from datetime import date as DateType

from pydantic import BaseModel

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    typed_runner,
)
from app.domains.health import service as health_service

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
