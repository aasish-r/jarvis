from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.health.models import (
    HealthIssue,
    HealthOccurrence,
    HealthOccurrenceAttachment,
    VisitBrief,
)
from app.domains.health.occurrences import covered_dates, merged_issue_ids, observed_runs
from app.domains.health.periods import period_overlap
from app.domains.health.schemas import VisitBriefCreate, VisitBriefUpdate


async def _issues(
    db: AsyncSession, user_id: str, domain: str, issue_ids: list[str]
) -> list[HealthIssue]:
    rows = (
        (
            await db.execute(
                select(HealthIssue).where(
                    HealthIssue.id.in_(issue_ids),
                    HealthIssue.user_id == user_id,
                    HealthIssue.domain == domain,
                )
            )
        )
        .scalars()
        .all()
    )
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


async def assemble_content(db: AsyncSession, user_id: str, brief: VisitBrief) -> str:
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
                    (HealthOccurrence.end_date.is_(None))
                    | (HealthOccurrence.end_date >= brief.date_from),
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

    lines = ["Patient-reported visit brief"]
    if brief.title:
        lines.append(brief.title)
    if brief.appointment_date:
        lines.append(f"Appointment date: {brief.appointment_date}")
    lines.append(f"Selected date range: {brief.date_from} to {brief.date_to}")
    if brief.help_note:
        lines.append(f"Help requested: {brief.help_note}")
    for issue in issues:
        items = by_issue[issue.id]
        days = _dates(items, brief.date_from, brief.date_to)
        lines.extend(["", f"{issue.display_name} — {issue.primary_category}"])
        if days:
            lines.extend(
                [
                    f"First reported: {min(days)}",
                    f"Latest reported: {max(days)}",
                    f"Reported on {len(days)} unique day(s)",
                ]
            )
            for start, end, count in observed_runs(list(days)):
                lines.append(f"Observed run: {start} to {end} ({count} days)")
        severities = [item.severity for item in items if item.severity is not None]
        if severities:
            lines.append(f"Recorded severity/intensity: {min(severities)}–{max(severities)}")
        accompanying = _values(items, "accompanying")
        if accompanying:
            lines.append(f"Accompanying symptoms or feelings: {accompanying}")
        if brief.include_interventions:
            interventions = _values(items, "things_tried", "reported_response")
            if interventions:
                lines.append(f"Things tried and reported response: {interventions}")
        if brief.include_period_overlap and days:
            overlap = await period_overlap(db, user_id, days)
            lines.append(
                "Period overlap: "
                f"{overlap.overlap_days} of {overlap.reported_days} reported days "
                "overlapped with recorded bleeding"
            )
        if brief.include_excerpts:
            excerpts = [
                item
                for item in items
                if item.id in brief.excerpt_occurrence_ids and item.source_excerpt
            ]
            if excerpts:
                lines.append("Selected journal excerpts:")
                lines.extend(f"- {item.start_date}: {item.source_excerpt}" for item in excerpts)
    lines.extend(
        [
            "",
            "Missing data: only information recorded by the patient is included.",
            "Reports may be under-reported.",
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
    return brief


async def regenerate_brief(db: AsyncSession, user_id: str, brief_id: str) -> VisitBrief:
    brief = await get_brief(db, user_id, brief_id)
    brief.content_text = await assemble_content(db, user_id, brief)
    await db.flush()
    await db.refresh(brief)
    return brief
