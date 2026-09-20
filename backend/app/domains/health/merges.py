from datetime import date, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.health.constants import normalize_issue_name
from app.domains.health.models import (
    HealthIssue,
    HealthIssueAlias,
    HealthIssueMerge,
    HealthOccurrence,
)
from app.domains.health.occurrences import merged_issue_ids, summarize_issue
from app.domains.health.schemas import HealthMergeCandidate


async def _issue(db: AsyncSession, user_id: str, issue_id: str) -> HealthIssue:
    issue = await db.get(HealthIssue, issue_id)
    if issue is None or issue.user_id != user_id:
        raise LookupError("Issue not found")
    return issue


async def list_merge_candidates(
    db: AsyncSession,
    user_id: str,
    issue_id: str,
    date_from: date | None = None,
    date_to: date | None = None,
    *,
    include_period_overlap: bool = True,
    include_excerpts: bool = True,
) -> list[HealthMergeCandidate]:
    source = await _issue(db, user_id, issue_id)
    candidates = (
        (
            await db.execute(
                select(HealthIssue).where(
                    HealthIssue.user_id == user_id,
                    HealthIssue.domain == source.domain,
                    HealthIssue.merged_into_id.is_(None),
                    HealthIssue.id != source.id,
                )
            )
        )
        .scalars()
        .all()
    )
    result = []
    for candidate in candidates:
        summary = await summarize_issue(
            db,
            user_id,
            candidate,
            date_from,
            date_to,
            include_period_overlap=include_period_overlap,
        )
        candidate_ids = await merged_issue_ids(db, user_id, candidate.id)
        excerpts = (
            []
            if not include_excerpts
            else (
                (
                    await db.execute(
                        select(HealthOccurrence.source_excerpt)
                        .where(
                            HealthOccurrence.user_id == user_id,
                            HealthOccurrence.issue_id.in_(candidate_ids),
                            HealthOccurrence.source_excerpt.is_not(None),
                        )
                        .order_by(
                            HealthOccurrence.start_date.desc(), HealthOccurrence.created_at.desc()
                        )
                        .limit(3)
                    )
                )
                .scalars()
                .all()
            )
        )
        result.append(
            HealthMergeCandidate.model_validate(summary).model_copy(
                update={"recent_excerpts": excerpts}
            )
        )
    return result


async def _name_is_taken(
    db: AsyncSession, user_id: str, domain: str, normalized_name: str, allowed_ids: set[str]
) -> bool:
    issues = (
        (
            await db.execute(
                select(HealthIssue.id).where(
                    HealthIssue.user_id == user_id,
                    HealthIssue.domain == domain,
                    HealthIssue.normalized_name == normalized_name,
                    HealthIssue.merged_into_id.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    aliases = (
        (
            await db.execute(
                select(HealthIssueAlias.issue_id).where(
                    HealthIssueAlias.user_id == user_id,
                    HealthIssueAlias.domain == domain,
                    HealthIssueAlias.normalized_name == normalized_name,
                )
            )
        )
        .scalars()
        .all()
    )
    return any(issue_id not in allowed_ids for issue_id in [*issues, *aliases])


async def merge_issues(
    db: AsyncSession,
    user_id: str,
    source_issue_id: str,
    destination_issue_id: str,
    canonical_name: str,
    primary_category: str,
) -> HealthIssueMerge:
    if source_issue_id == destination_issue_id:
        raise ValueError("Cannot merge an issue into itself")
    source = await _issue(db, user_id, source_issue_id)
    destination = await _issue(db, user_id, destination_issue_id)
    if source.domain != destination.domain:
        raise ValueError("Issues must have the same domain")
    if source.merged_into_id or destination.merged_into_id:
        raise ValueError("Only unmerged issues can be merged")
    normalized_name = normalize_issue_name(canonical_name)
    if await _name_is_taken(
        db, user_id, source.domain, normalized_name, {source.id, destination.id}
    ):
        raise ValueError("Canonical name already belongs to another issue")

    merge = HealthIssueMerge(
        user_id=user_id,
        source_issue_id=source.id,
        destination_issue_id=destination.id,
        destination_name_before=destination.display_name,
        destination_normalized_name_before=destination.normalized_name,
        destination_category_before=destination.primary_category,
        created_at=datetime.now(),
        source_issue=source,
        destination_issue=destination,
    )
    db.add(merge)
    await db.flush()
    destination.display_name = canonical_name
    destination.normalized_name = normalized_name
    destination.primary_category = primary_category
    db.add(
        HealthIssueAlias(
            user_id=user_id,
            domain=source.domain,
            issue_id=destination.id,
            merge_id=merge.id,
            display_name=source.display_name,
            normalized_name=source.normalized_name,
        )
    )
    source.merged_into_id = destination.id
    await db.flush()
    write_effect(EffectResource.health)
    return merge


async def reverse_merge(db: AsyncSession, user_id: str, merge_id: str) -> HealthIssueMerge:
    merge = await db.get(HealthIssueMerge, merge_id)
    if merge is None or merge.user_id != user_id:
        raise LookupError("Merge not found")
    if merge.reversed_at is not None:
        raise ValueError("Merge is already reversed")
    newer_merge = (
        await db.execute(
            select(HealthIssueMerge.id).where(
                HealthIssueMerge.user_id == user_id,
                HealthIssueMerge.destination_issue_id == merge.destination_issue_id,
                HealthIssueMerge.reversed_at.is_(None),
                HealthIssueMerge.created_at > merge.created_at,
            )
        )
    ).scalar_one_or_none()
    if newer_merge is not None:
        raise ValueError("Reverse merges newest first")
    source = await _issue(db, user_id, merge.source_issue_id)
    destination = await _issue(db, user_id, merge.destination_issue_id)
    if source.merged_into_id != destination.id:
        raise ValueError("Merge state is no longer reversible")
    await db.execute(delete(HealthIssueAlias).where(HealthIssueAlias.merge_id == merge.id))
    destination.display_name = merge.destination_name_before
    destination.normalized_name = merge.destination_normalized_name_before
    destination.primary_category = merge.destination_category_before
    source.merged_into_id = None
    merge.reversed_at = datetime.now()
    merge.source_issue = source
    merge.destination_issue = destination
    await db.flush()
    write_effect(EffectResource.health)
    return merge
