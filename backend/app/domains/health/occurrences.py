from __future__ import annotations

from datetime import date, timedelta
from typing import NamedTuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import User
from app.domains.health.constants import infer_health_category, normalize_issue_name
from app.domains.health.models import HealthIssue, HealthIssueAlias, HealthOccurrence
from app.domains.health.schemas import (
    HealthIssueSummary,
    HealthOccurrenceCreate,
    HealthPeriodTimelineItem,
    HealthRecordAuthor,
    HealthTimelineItem,
)
from app.domains.health.similarity import assess_health_similarity


class ObservedRun(NamedTuple):
    start_date: date
    end_date: date
    day_count: int


class QuickAddResult(NamedTuple):
    issue: HealthIssue | None
    occurrence: HealthOccurrence | None
    merge: object | None
    review_candidate: HealthIssue | None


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
                HealthIssue.status == "open",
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
                    HealthIssue.status == "open",
                )
            )
        ).scalar_one_or_none()
    while issue is not None and issue.merged_into_id:
        issue = await db.get(HealthIssue, issue.merged_into_id)
    return issue if issue is not None and issue.status == "open" else None


async def create_occurrence(
    db: AsyncSession,
    user_id: str,
    payload: HealthOccurrenceCreate,
    *,
    recorded_by_user_id: str | None = None,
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
            categories = (
                (
                    await db.execute(
                        select(HealthIssue.primary_category).where(
                            HealthIssue.user_id == user_id,
                            HealthIssue.domain == payload.domain,
                        )
                    )
                )
                .scalars()
                .all()
            )
            issue = HealthIssue(
                user_id=user_id,
                domain=payload.domain,
                display_name=payload.issue_name,
                normalized_name=normalize_issue_name(payload.issue_name),
                primary_category=payload.category
                or infer_health_category(payload.domain, payload.issue_name, categories),
            )
            db.add(issue)
            await db.flush()

    values = payload.model_dump(
        exclude={
            "domain",
            "issue_id",
            "issue_name",
            "category",
            "attachment_ids",
            "merge_resolution",
        }
    )
    occurrence = HealthOccurrence(
        user_id=user_id,
        recorded_by_user_id=recorded_by_user_id or user_id,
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


async def resolve_quick_add(
    db: AsyncSession,
    user_id: str,
    payload: HealthOccurrenceCreate,
    *,
    recorded_by_user_id: str | None = None,
    allow_merge: bool = True,
) -> QuickAddResult:
    if not allow_merge:
        issue, occurrence = await create_occurrence(
            db, user_id, payload, recorded_by_user_id=recorded_by_user_id
        )
        return QuickAddResult(issue, occurrence, None, None)
    if payload.issue_id or payload.merge_resolution == "separate" or not payload.issue_name:
        issue, occurrence = await create_occurrence(
            db, user_id, payload, recorded_by_user_id=recorded_by_user_id
        )
        return QuickAddResult(issue, occurrence, None, None)
    exact = await find_exact_issue(db, user_id, payload.domain, payload.issue_name)
    if exact is not None:
        issue, occurrence = await create_occurrence(
            db, user_id, payload, recorded_by_user_id=recorded_by_user_id
        )
        return QuickAddResult(issue, occurrence, None, None)
    decision = await assess_health_similarity(db, user_id, payload.domain, payload.issue_name)
    candidate = (
        await db.get(HealthIssue, decision.candidate_issue_id)
        if decision.candidate_issue_id
        else None
    )
    if (
        candidate is None
        or candidate.user_id != user_id
        or candidate.domain != payload.domain
        or candidate.merged_into_id
        or candidate.status != "open"
    ):
        decision = decision.model_copy(update={"action": "separate", "candidate_issue_id": None})
    if decision.action == "review":
        return QuickAddResult(None, None, None, candidate)
    issue, occurrence = await create_occurrence(
        db, user_id, payload, recorded_by_user_id=recorded_by_user_id
    )
    if decision.action != "auto_merge":
        return QuickAddResult(issue, occurrence, None, None)
    from app.domains.health.merges import merge_issues

    merge = await merge_issues(
        db, user_id, issue.id, candidate.id, candidate.display_name, candidate.primary_category
    )
    return QuickAddResult(candidate, occurrence, merge, None)


async def merged_issue_ids(db: AsyncSession, user_id: str, issue_id: str) -> list[str]:
    sources = await db.execute(
        select(HealthIssue.id).where(
            HealthIssue.user_id == user_id, HealthIssue.merged_into_id == issue_id
        )
    )
    return [issue_id, *sources.scalars().all()]


async def set_issue_status(
    db: AsyncSession,
    user_id: str,
    issue_id: str,
    status: str,
    resolved_at: date | None,
) -> HealthIssue:
    issue = await db.get(HealthIssue, issue_id)
    if issue is None or issue.user_id != user_id:
        raise LookupError("Issue not found")
    if issue.merged_into_id:
        raise ValueError("Cannot write through a merged issue")
    issue.status = status
    issue.resolved_at = resolved_at if status == "resolved" else None
    await db.flush()
    await db.refresh(issue)
    return issue


async def list_timeline(
    db: AsyncSession,
    user_id: str,
    date_from: date | None,
    date_to: date | None,
    *,
    status: str = "open",
    include_period_data: bool = True,
) -> list[HealthTimelineItem | HealthPeriodTimelineItem]:
    statement = (
        select(HealthOccurrence, HealthIssue)
        .join(HealthIssue, HealthOccurrence.issue_id == HealthIssue.id)
        .where(HealthOccurrence.user_id == user_id, HealthIssue.user_id == user_id)
    )
    if date_to:
        statement = statement.where(HealthOccurrence.start_date <= date_to)
    if date_from:
        statement = statement.where(
            func.coalesce(HealthOccurrence.end_date, HealthOccurrence.start_date) >= date_from
        )
    statement = statement.where(HealthIssue.status == status)
    rows = await db.execute(
        statement.order_by(
            HealthOccurrence.start_date, HealthOccurrence.time_of_day, HealthOccurrence.id
        )
    )
    items: list[HealthTimelineItem | HealthPeriodTimelineItem] = []
    for occurrence, issue in rows:
        timing = None
        if include_period_data:
            from app.domains.health.periods import cycle_context

            timing = await cycle_context(db, user_id, occurrence.start_date)
        items.append(
            HealthTimelineItem(
                occurrence_id=occurrence.id,
                issue_id=issue.id,
                issue_name=issue.display_name,
                domain=issue.domain,
                start_date=occurrence.start_date,
                end_date=occurrence.end_date,
                severity=occurrence.severity,
                context=occurrence.user_context,
                issue_status=issue.status,
                recorded_by=HealthRecordAuthor.model_validate(
                    await db.get(User, occurrence.recorded_by_user_id)
                ),
                cycle_timing=timing.label if timing else None,
            )
        )
    if include_period_data:
        from app.domains.health.constants import BLEED_FLOWS
        from app.domains.health.periods import list_bleed_days, list_cycles

        cycles = await list_cycles(db, user_id, date_from or date.min, date_to or date.max)
        for cycle in cycles:
            bleed_days = await list_bleed_days(
                db,
                user_id,
                cycle.start_date,
                cycle.end_date or date_to or date.max,
            )
            flows = list(dict.fromkeys(day.flow for day in bleed_days if day.flow in BLEED_FLOWS))
            author = await db.get(User, cycle.recorded_by_user_id)
            items.append(
                HealthPeriodTimelineItem(
                    period_id=cycle.id,
                    start_date=cycle.start_date,
                    end_date=cycle.end_date,
                    flow_summary=", ".join(flows) or None,
                    recorded_by=HealthRecordAuthor.model_validate(author),
                )
            )
    items.sort(
        key=lambda item: (
            item.start_date,
            0 if item.item_type == "period" else 1,
            item.period_id if item.item_type == "period" else item.occurrence_id,
        )
    )
    return items


async def summarize_issue(
    db: AsyncSession,
    user_id: str,
    issue: HealthIssue,
    date_from: date | None = None,
    date_to: date | None = None,
    *,
    include_period_overlap: bool = True,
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
    if not include_period_overlap:
        return summary
    try:
        from app.domains.health.periods import period_overlap
    except ImportError:
        return summary
    return summary.model_copy(update={"period_overlap": await period_overlap(db, user_id, days)})
