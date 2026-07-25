from __future__ import annotations

from datetime import date, timedelta
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.health.constants import normalize_issue_name
from app.domains.health.models import HealthIssue, HealthIssueAlias, HealthOccurrence
from app.domains.health.schemas import HealthIssueSummary, HealthOccurrenceCreate


class ObservedRun(NamedTuple):
    start_date: date
    end_date: date
    day_count: int


def covered_dates(start_date: date, end_date: date | None = None):
    current = start_date
    final = end_date or start_date
    while current <= final:
        yield current
        current += timedelta(days=1)


def observed_runs(dates: list[date]) -> list[ObservedRun]:
    unique_dates = sorted(set(dates))
    if not unique_dates:
        return []
    runs: list[ObservedRun] = []
    start = previous = unique_dates[0]
    for current in unique_dates[1:]:
        if current != previous + timedelta(days=1):
            if (previous - start).days >= 1:
                runs.append(ObservedRun(start, previous, (previous - start).days + 1))
            start = current
        previous = current
    if (previous - start).days >= 1:
        runs.append(ObservedRun(start, previous, (previous - start).days + 1))
    return runs


async def find_exact_issue(
    db: AsyncSession, user_id: str, domain: str, name: str
) -> HealthIssue | None:
    normalized_name = normalize_issue_name(name)
    issue = (
        await db.execute(
            select(HealthIssue).where(
                HealthIssue.user_id == user_id,
                HealthIssue.domain == domain,
                HealthIssue.normalized_name == normalized_name,
            )
        )
    ).scalar_one_or_none()
    if issue is None:
        issue = (
            await db.execute(
                select(HealthIssue)
                .join(HealthIssueAlias, HealthIssueAlias.issue_id == HealthIssue.id)
                .where(
                    HealthIssueAlias.user_id == user_id,
                    HealthIssueAlias.domain == domain,
                    HealthIssueAlias.normalized_name == normalized_name,
                )
            )
        ).scalar_one_or_none()
    while issue is not None and issue.merged_into_id:
        issue = await db.get(HealthIssue, issue.merged_into_id)
    return issue


async def create_occurrence(
    db: AsyncSession,
    user_id: str,
    payload: HealthOccurrenceCreate,
    *,
    source_type: str = "direct",
    source_journal_id: str | None = None,
    source_suggestion_id: str | None = None,
    source_excerpt: str | None = None,
) -> tuple[HealthIssue, HealthOccurrence]:
    if source_suggestion_id:
        existing = (
            await db.execute(
                select(HealthOccurrence).where(
                    HealthOccurrence.user_id == user_id,
                    HealthOccurrence.source_suggestion_id == source_suggestion_id,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return await db.get(HealthIssue, existing.issue_id), existing

    issue = None
    if payload.issue_id:
        issue = await db.get(HealthIssue, payload.issue_id)
        if issue is None or issue.user_id != user_id or issue.domain != payload.domain:
            raise LookupError("Issue not found")
        if issue.merged_into_id:
            raise ValueError("Cannot write through a merged issue")
    elif payload.issue_name:
        issue = await find_exact_issue(db, user_id, payload.domain, payload.issue_name)
        if issue is None:
            if payload.category is None:
                raise ValueError("Category is required when creating a new issue")
            issue = HealthIssue(
                user_id=user_id,
                domain=payload.domain,
                display_name=payload.issue_name,
                normalized_name=normalize_issue_name(payload.issue_name),
                primary_category=payload.category,
            )
            db.add(issue)
            await db.flush()

    values = payload.model_dump(
        exclude={"domain", "issue_id", "issue_name", "category", "attachment_ids"}
    )
    occurrence = HealthOccurrence(
        user_id=user_id,
        issue_id=issue.id,
        source_type=source_type,
        **values,
        **(
            {
                "source_journal_id": source_journal_id,
                "source_suggestion_id": source_suggestion_id,
                "source_excerpt": source_excerpt,
            }
            if source_type == "journal"
            else {}
        ),
    )
    db.add(occurrence)
    await db.flush()
    return issue, occurrence


async def merged_issue_ids(db: AsyncSession, user_id: str, issue_id: str) -> list[str]:
    sources = await db.execute(
        select(HealthIssue.id).where(
            HealthIssue.user_id == user_id, HealthIssue.merged_into_id == issue_id
        )
    )
    return [issue_id, *sources.scalars().all()]


async def summarize_issue(
    db: AsyncSession,
    user_id: str,
    issue: HealthIssue,
    date_from: date | None = None,
    date_to: date | None = None,
) -> HealthIssueSummary:
    issue_ids = await merged_issue_ids(db, user_id, issue.id)
    occurrences = (
        (
            await db.execute(
                select(HealthOccurrence).where(
                    HealthOccurrence.user_id == user_id, HealthOccurrence.issue_id.in_(issue_ids)
                )
            )
        )
        .scalars()
        .all()
    )
    days = {
        covered
        for occurrence in occurrences
        for covered in covered_dates(occurrence.start_date, occurrence.end_date)
        if (date_from is None or covered >= date_from) and (date_to is None or covered <= date_to)
    }
    summary = HealthIssueSummary.model_validate(issue).model_copy(
        update={
            "first_reported_date": min(days) if days else None,
            "latest_reported_date": max(days) if days else None,
            "reported_day_count": len(days),
            "observed_runs": [(run.start_date, run.end_date) for run in observed_runs(list(days))],
        }
    )
    try:
        from app.domains.health.periods import period_overlap
    except ImportError:
        return summary
    return summary.model_copy(update={"period_overlap": await period_overlap(db, user_id, days)})
