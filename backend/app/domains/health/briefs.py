from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.health.models import (
    HealthIssue,
    HealthOccurrence,
    HealthOccurrenceAttachment,
    VisitBrief,
)
from app.domains.health.occurrences import covered_dates, merged_issue_ids, observed_runs
from app.domains.health.periods import cycle_context, period_overlap
from app.domains.health.schemas import VisitBriefCreate, VisitBriefUpdate


async def _issues(
    db: AsyncSession, user_id: str, scope: str, issue_ids: list[str]
) -> list[HealthIssue]:
    filters = [HealthIssue.id.in_(issue_ids), HealthIssue.user_id == user_id]
    if scope != "combined":
        filters.append(HealthIssue.domain == scope)
    rows = (await db.execute(select(HealthIssue).where(*filters))).scalars().all()
    if len(rows) != len(set(issue_ids)):
        raise LookupError("Issue not found")
    by_id = {issue.id: issue for issue in rows}
    return [by_id[issue_id] for issue_id in issue_ids]


async def _selected_issue_ids(
    db: AsyncSession, user_id: str, issues: list[HealthIssue]
) -> list[str]:
    result: list[str] = []
    for issue in issues:
        result.extend(await merged_issue_ids(db, user_id, issue.id))
    return result


async def _validate_images(
    db: AsyncSession, user_id: str, issue_ids: list[str], attachment_ids: list[str]
) -> None:
    if not attachment_ids:
        return
    rows = (
        (
            await db.execute(
                select(HealthOccurrenceAttachment.attachment_id)
                .join(HealthOccurrence)
                .where(
                    HealthOccurrence.user_id == user_id,
                    HealthOccurrence.issue_id.in_(issue_ids),
                    HealthOccurrenceAttachment.attachment_id.in_(attachment_ids),
                )
            )
        )
        .scalars()
        .all()
    )
    if len(rows) != len(set(attachment_ids)):
        raise LookupError("Image attachment not found")


async def _validate_excerpts(
    db: AsyncSession, user_id: str, issue_ids: list[str], occurrence_ids: list[str]
) -> None:
    if not occurrence_ids:
        return
    rows = (
        (
            await db.execute(
                select(HealthOccurrence.id).where(
                    HealthOccurrence.id.in_(occurrence_ids),
                    HealthOccurrence.user_id == user_id,
                    HealthOccurrence.issue_id.in_(issue_ids),
                    HealthOccurrence.source_excerpt.is_not(None),
                )
            )
        )
        .scalars()
        .all()
    )
    if len(rows) != len(set(occurrence_ids)):
        raise LookupError("Excerpt occurrence not found")


def _dates(occurrences: list[HealthOccurrence], date_from: date, date_to: date) -> set[date]:
    return {
        day
        for occurrence in occurrences
        for day in covered_dates(occurrence.start_date, occurrence.end_date)
        if date_from <= day <= date_to
    }


def _values(occurrences: list[HealthOccurrence], *fields: str) -> str | None:
    values = [getattr(occurrence, field) for occurrence in occurrences for field in fields]
    unique = list(dict.fromkeys(value for value in values if value))
    return "; ".join(unique) or None


async def assemble_content(
    db: AsyncSession,
    user_id: str,
    brief: VisitBrief,
    *,
    include_period_data: bool = True,
    include_excluded: bool = True,
) -> str:
    issues = await _issues(db, user_id, brief.domain, brief.issue_ids)
    selected_ids = await _selected_issue_ids(db, user_id, issues)
    occurrences = (
        (
            await db.execute(
                select(HealthOccurrence)
                .where(
                    HealthOccurrence.user_id == user_id,
                    HealthOccurrence.issue_id.in_(selected_ids),
                    HealthOccurrence.start_date <= brief.date_to,
                    func.coalesce(HealthOccurrence.end_date, HealthOccurrence.start_date)
                    >= brief.date_from,
                )
                .order_by(
                    HealthOccurrence.start_date, HealthOccurrence.end_date, HealthOccurrence.id
                )
            )
        )
        .scalars()
        .all()
    )
    by_issue = {issue.id: [] for issue in issues}
    for issue in issues:
        source_ids = set(await merged_issue_ids(db, user_id, issue.id))
        by_issue[issue.id] = [item for item in occurrences if item.issue_id in source_ids]

    lines = ["Patient-reported visit summary"]
    if brief.title:
        lines.append(f"Visit: {brief.title}")
    if brief.appointment_date:
        lines.append(f"Appointment: {brief.appointment_date}")
    lines.append(f"Reporting period: {brief.date_from} to {brief.date_to}")
    if brief.help_note:
        lines.append(f"Reason for visit: {brief.help_note}")
    lines.extend(["", "Main concerns"])
    if brief.domain == "combined":
        physical_items = [
            item for issue in issues if issue.domain == "physical" for item in by_issue[issue.id]
        ]
        mental_items = [
            item for issue in issues if issue.domain == "mental" for item in by_issue[issue.id]
        ]
        physical_days = _dates(physical_items, brief.date_from, brief.date_to)
        mental_days = _dates(mental_items, brief.date_from, brief.date_to)
        same_dates = sorted(physical_days & mental_days)
        if same_dates:
            lines.append(
                "Both physical and mental concerns were recorded on "
                f"{', '.join(map(str, same_dates))}."
            )
    current_domain = None
    for issue in issues:
        items = by_issue[issue.id]
        days = _dates(items, brief.date_from, brief.date_to)
        if brief.domain == "combined" and issue.domain != current_domain:
            lines.extend(["", f"{issue.domain.title()} health"])
            current_domain = issue.domain
        lines.extend(["", issue.display_name])
        if not days:
            lines.append("No reports recorded in this date range.")
            continue
        day_label = "day" if len(days) == 1 else "days"
        lines.append(f"Reported on {len(days)} {day_label}, from {min(days)} to {max(days)}.")
        runs = observed_runs(list(days))
        if runs:
            longest = max(runs, key=lambda run: run.day_count)
            if longest.day_count == len(days):
                lines.append(f"Pattern: a continuous {longest.day_count}-day run.")
            else:
                lines.append(
                    "Longest continuous run: "
                    f"{longest.start_date} to {longest.end_date} ({longest.day_count} days)."
                )
        severities = [item.severity for item in items if item.severity is not None]
        if severities:
            low, high = min(severities), max(severities)
            severity = f"{low}/10" if low == high else f"{low}–{high}/10"
            lines.append(f"Severity recorded: {severity}.")
        accompanying = _values(items, "accompanying")
        if accompanying:
            lines.append(f"Associated symptoms: {accompanying}.")
        if brief.include_interventions:
            things_tried = _values(items, "things_tried")
            response = _values(items, "reported_response")
            if things_tried:
                line = f"Tried: {things_tried}."
                if response:
                    line += f" Reported response: {response}."
                lines.append(line)
            elif response:
                lines.append(f"Reported response: {response}.")
        if include_period_data and brief.include_period_overlap and days:
            timing = []
            for day in sorted(days):
                label = (await cycle_context(db, user_id, day)).label
                if label:
                    timing.append(label)
            if timing:
                lines.append(f"Cycle timing: {'; '.join(dict.fromkeys(timing))}.")
            else:
                overlap = await period_overlap(db, user_id, days)
                lines.append(
                    "Period overlap: "
                    f"{overlap.overlap_days} of {overlap.reported_days} reported days "
                    "overlapped with recorded bleeding"
                )
        if include_excluded and brief.include_excerpts:
            excerpts = [
                item
                for item in items
                if item.id in brief.excerpt_occurrence_ids and item.source_excerpt
            ]
            if excerpts:
                lines.append("Selected journal note:")
                lines.extend(f"- {item.start_date}: {item.source_excerpt}" for item in excerpts)
    lines.extend(
        [
            "",
            "This is patient-reported information, not a diagnosis.",
            "Only recorded information is included and may be incomplete.",
        ]
    )
    return "\n".join(lines)


async def create_brief(db: AsyncSession, user_id: str, data: VisitBriefCreate) -> VisitBrief:
    issues = await _issues(db, user_id, data.domain, data.issue_ids)
    selected_ids = await _selected_issue_ids(db, user_id, issues)
    await _validate_excerpts(db, user_id, selected_ids, data.excerpt_occurrence_ids)
    await _validate_images(db, user_id, selected_ids, data.image_attachment_ids)
    brief = VisitBrief(user_id=user_id, **data.model_dump())
    db.add(brief)
    await db.flush()
    brief.content_text = await assemble_content(db, user_id, brief)
    await db.flush()
    await db.refresh(brief)
    write_effect(EffectResource.health)
    return brief


async def list_briefs(db: AsyncSession, user_id: str, domain: str) -> list[VisitBrief]:
    return list(
        (
            await db.execute(
                select(VisitBrief)
                .where(VisitBrief.user_id == user_id, VisitBrief.domain == domain)
                .order_by(VisitBrief.created_at.desc())
            )
        ).scalars()
    )


async def get_brief(db: AsyncSession, user_id: str, brief_id: str) -> VisitBrief:
    brief = await db.get(VisitBrief, brief_id)
    if brief is None or brief.user_id != user_id:
        raise LookupError("Brief not found")
    return brief


async def update_brief(
    db: AsyncSession, user_id: str, brief_id: str, data: VisitBriefUpdate
) -> VisitBrief:
    brief = await get_brief(db, user_id, brief_id)
    values = data.model_dump(exclude_unset=True)
    if ("date_from" in values and values["date_from"] is None) or (
        "date_to" in values and values["date_to"] is None
    ):
        raise ValueError("Date range is required")
    date_from = values.get("date_from", brief.date_from)
    date_to = values.get("date_to", brief.date_to)
    if date_to < date_from:
        raise ValueError("date_to must not be before date_from")
    issue_ids = values.get("issue_ids", brief.issue_ids)
    if not issue_ids:
        raise ValueError("At least one issue_id is required")
    issues = await _issues(db, user_id, brief.domain, issue_ids)
    selected_ids = await _selected_issue_ids(db, user_id, issues)
    excerpt_ids = values.get("excerpt_occurrence_ids", brief.excerpt_occurrence_ids)
    await _validate_excerpts(db, user_id, selected_ids, excerpt_ids)
    image_ids = values.get("image_attachment_ids", brief.image_attachment_ids)
    await _validate_images(db, user_id, selected_ids, image_ids)
    for key, value in values.items():
        setattr(brief, key, value)
    await db.flush()
    await db.refresh(brief)
    write_effect(EffectResource.health)
    return brief


async def regenerate_brief(db: AsyncSession, user_id: str, brief_id: str) -> VisitBrief:
    brief = await get_brief(db, user_id, brief_id)
    brief.content_text = await assemble_content(db, user_id, brief)
    await db.flush()
    await db.refresh(brief)
    write_effect(EffectResource.health)
    return brief
