"""Service boundary for health occurrences, issues, and access.

Routers validate HTTP input and resolve the acting profile, then delegate here.
This module owns the ORM statements, merge guards, attachment handling, and
serialization for those resources, so the behavior can be exercised below HTTP.

The module raises ``LookupError`` for missing/unauthorized resources and the two
``ValueError`` subclasses below for domain conflicts; routers map those to the
appropriate HTTP status.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.models import User
from app.domains.health.access import active_grant, resolve_period_profile
from app.domains.health.attachments import claim_attachments, delete_occurrence_attachments
from app.domains.health.constants import normalize_issue_name
from app.domains.health.models import (
    HealthIssue,
    HealthIssueAlias,
    HealthIssueMerge,
    HealthOccurrence,
    HealthOccurrenceAttachment,
    HealthProfileAccess,
)
from app.domains.health.occurrences import (
    QuickAddResult,
    merged_issue_ids,
    resolve_quick_add,
    summarize_issue,
)
from app.domains.health.schemas import (
    HealthAccessResponse,
    HealthIssueDetail,
    HealthIssuePatch,
    HealthIssueSummary,
    HealthOccurrenceCreate,
    HealthOccurrenceResponse,
    HealthOccurrenceUpdate,
    HealthRecordAuthor,
)


class CannotWriteThroughMergedIssueError(ValueError):
    """A mutation targeted an issue that has been merged into another."""


class InvalidDateRangeError(ValueError):
    """An end date precedes its start date."""


async def can_view_period(db: AsyncSession, actor_id: str, owner_id: str) -> bool:
    if actor_id == owner_id:
        return True
    try:
        await resolve_period_profile(db, actor_id, owner_id, "view")
    except LookupError:
        return False
    return True


async def create_occurrence(
    db: AsyncSession,
    *,
    owner_id: str,
    actor_id: str,
    payload: HealthOccurrenceCreate,
) -> QuickAddResult:
    """Resolve a quick-add into an issue/occurrence and claim its attachments.

    Returns the raw result so the router can render either the review candidate
    or the saved issue/occurrence without reaching into the ORM.
    """
    async with db.begin_nested():
        grant = await active_grant(db, owner_id, actor_id)
        allow_merge = owner_id == actor_id or (grant is not None and grant.role == "manager")
        result = await resolve_quick_add(
            db,
            owner_id,
            payload,
            recorded_by_user_id=actor_id,
            allow_merge=allow_merge,
        )
        if result.review_candidate is not None:
            return result
        await claim_attachments(db, actor_id, result.occurrence.id, payload.attachment_ids)
    return result


async def _owned_occurrence(
    db: AsyncSession, owner_id: str, occurrence_id: str
) -> HealthOccurrence:
    occurrence = await db.get(HealthOccurrence, occurrence_id)
    if occurrence is None or occurrence.user_id != owner_id:
        raise LookupError("Occurrence not found")
    return occurrence


async def _guard_merged(db: AsyncSession, occurrence: HealthOccurrence) -> None:
    issue = await db.get(HealthIssue, occurrence.issue_id)
    if issue is not None and issue.merged_into_id:
        raise CannotWriteThroughMergedIssueError("Cannot write through a merged issue")


async def update_occurrence(
    db: AsyncSession,
    *,
    owner_id: str,
    occurrence_id: str,
    payload: HealthOccurrenceUpdate,
) -> HealthOccurrence:
    occurrence = await _owned_occurrence(db, owner_id, occurrence_id)
    await _guard_merged(db, occurrence)
    values = payload.model_dump(exclude_unset=True)
    start_date = values.get("start_date", occurrence.start_date)
    end_date = values.get("end_date", occurrence.end_date)
    if end_date and end_date < start_date:
        raise InvalidDateRangeError("Invalid date range")
    for key, value in values.items():
        setattr(occurrence, key, value)
    await db.flush()
    await db.refresh(occurrence)
    write_effect(EffectResource.health)
    return occurrence


async def delete_occurrence(db: AsyncSession, *, owner_id: str, occurrence_id: str) -> None:
    occurrence = await _owned_occurrence(db, owner_id, occurrence_id)
    await _guard_merged(db, occurrence)
    await delete_occurrence_attachments(db, owner_id, occurrence.id)
    await db.delete(occurrence)
    await db.flush()
    write_effect(EffectResource.health)


async def get_issue(db: AsyncSession, owner_id: str, issue_id: str) -> HealthIssue:
    issue = await db.get(HealthIssue, issue_id)
    if issue is None or issue.user_id != owner_id or issue.deleted_at is not None:
        raise LookupError("Issue not found")
    return issue


async def delete_issue(db: AsyncSession, *, owner_id: str, issue_id: str) -> HealthIssue:
    """Soft-delete a condition (#576): hide it everywhere, keep its episodes."""
    issue = await get_issue(db, owner_id, issue_id)
    if issue.merged_into_id:
        raise CannotWriteThroughMergedIssueError("Cannot write through a merged issue")
    issue.deleted_at = datetime.now(UTC)
    await db.flush()
    write_effect(EffectResource.health)
    return issue


async def restore_issue(db: AsyncSession, *, owner_id: str, issue_id: str) -> HealthIssue:
    """Undo ``delete_issue``: the condition returns with all its episodes."""
    issue = await db.get(HealthIssue, issue_id)
    if issue is None or issue.user_id != owner_id:
        raise LookupError("Issue not found")
    issue.deleted_at = None
    await db.flush()
    await db.refresh(issue)
    write_effect(EffectResource.health)
    return issue


async def update_issue(
    db: AsyncSession,
    *,
    owner_id: str,
    issue_id: str,
    payload: HealthIssuePatch,
) -> HealthIssue:
    issue = await get_issue(db, owner_id, issue_id)
    if issue.merged_into_id:
        raise CannotWriteThroughMergedIssueError("Cannot write through a merged issue")
    values = payload.model_dump(exclude_unset=True)
    if "display_name" in values:
        issue.display_name = values["display_name"]
        issue.normalized_name = normalize_issue_name(values["display_name"])
    if "primary_category" in values:
        issue.primary_category = values["primary_category"]
    await db.flush()
    write_effect(EffectResource.health)
    return issue


async def list_issues(
    db: AsyncSession,
    *,
    owner_id: str,
    domain: str,
    date_from: date | None,
    date_to: date | None,
    category: str | None,
    status: str,
    include_period_overlap: bool,
) -> list[HealthIssueSummary]:
    statement = select(HealthIssue).where(
        HealthIssue.user_id == owner_id,
        HealthIssue.domain == domain,
        HealthIssue.merged_into_id.is_(None),
        HealthIssue.deleted_at.is_(None),
    )
    if category:
        statement = statement.where(HealthIssue.primary_category == category)
    if status != "all":
        statement = statement.where(HealthIssue.status == status)
    issues = (await db.execute(statement)).scalars().all()
    summaries = [
        await summarize_issue(
            db,
            owner_id,
            issue,
            date_from,
            date_to,
            include_period_overlap=include_period_overlap,
        )
        for issue in issues
    ]
    return [summary for summary in summaries if summary.reported_day_count]


async def get_issue_detail(
    db: AsyncSession,
    *,
    owner_id: str,
    issue_id: str,
    date_from: date | None,
    date_to: date | None,
    include_period_overlap: bool,
    shared: bool,
) -> HealthIssueDetail:
    issue = await get_issue(db, owner_id, issue_id)
    if date_from and date_to and date_to < date_from:
        raise InvalidDateRangeError("Invalid date range")
    summary = await summarize_issue(
        db, owner_id, issue, date_from, date_to, include_period_overlap=include_period_overlap
    )
    issue_ids = await merged_issue_ids(db, owner_id, issue.id)
    occurrences = (
        (
            await db.execute(
                select(HealthOccurrence).where(
                    HealthOccurrence.user_id == owner_id,
                    HealthOccurrence.issue_id.in_(issue_ids),
                )
            )
        )
        .scalars()
        .all()
    )
    return HealthIssueDetail.model_validate(summary).model_copy(
        update={
            "occurrences": [
                await serialize_occurrence(db, item, shared=shared) for item in occurrences
            ]
        }
    )


async def serialize_occurrence(
    db: AsyncSession, occurrence: HealthOccurrence, *, shared: bool = False
) -> HealthOccurrenceResponse:
    values = {
        field: getattr(occurrence, field)
        for field in HealthOccurrenceResponse.model_fields
        if field not in {"attachments", "recorded_by"}
    }
    attachments = (
        []
        if shared
        else (
            (
                await db.execute(
                    select(HealthOccurrenceAttachment).where(
                        HealthOccurrenceAttachment.occurrence_id == occurrence.id
                    )
                )
            )
            .scalars()
            .all()
        )
    )
    author = await db.get(User, occurrence.recorded_by_user_id)
    return HealthOccurrenceResponse.model_validate(
        {
            **values,
            "attachments": attachments,
            **(
                {
                    "source_type": None,
                    "source_journal_id": None,
                    "source_suggestion_id": None,
                    "source_excerpt": None,
                }
                if shared
                else {}
            ),
            "recorded_by": HealthRecordAuthor.model_validate(author),
        }
    )


async def get_access_grant(db: AsyncSession, access_id: str) -> HealthProfileAccess:
    grant = await db.get(HealthProfileAccess, access_id)
    if grant is None:
        raise LookupError("Access grant not found")
    return grant


async def list_access_grants(db: AsyncSession, owner_id: str) -> list[HealthProfileAccess]:
    return list(
        (
            await db.execute(
                select(HealthProfileAccess).where(
                    HealthProfileAccess.owner_user_id == owner_id,
                    HealthProfileAccess.revoked_at.is_(None),
                )
            )
        ).scalars()
    )


async def list_invitations(db: AsyncSession, member_id: str) -> list[HealthProfileAccess]:
    return list(
        (
            await db.execute(
                select(HealthProfileAccess).where(
                    HealthProfileAccess.member_user_id == member_id,
                    HealthProfileAccess.status == "pending",
                    HealthProfileAccess.revoked_at.is_(None),
                )
            )
        ).scalars()
    )


async def serialize_access(db: AsyncSession, grant: HealthProfileAccess) -> HealthAccessResponse:
    owner = await db.get(User, grant.owner_user_id)
    member = await db.get(User, grant.member_user_id)
    return HealthAccessResponse(
        id=grant.id,
        owner_user_id=grant.owner_user_id,
        member_user_id=grant.member_user_id,
        owner_name=owner.name,
        member_name=member.name,
        role=grant.role,
        period_role=grant.period_role,
        status=grant.status,
        invited_at=grant.invited_at,
        accepted_at=grant.accepted_at,
        revoked_at=grant.revoked_at,
    )


# --- owner-only Assistant summary (T3/#302) --------------------------------


@dataclass(frozen=True, slots=True)
class OwnerHealthOccurrence:
    """One recent occurrence, reduced to the owner-safe state fields.

    Deliberately excludes ``note``, ``user_context``, ``impact``,
    ``things_tried``, ``reported_response``, ``body_area``, ``duration_text`` and
    every ``source_*`` excerpt: the Assistant summarises that an issue occurred,
    not the medically sensitive prose describing it.
    """

    start_date: date
    end_date: date | None
    severity: int | None


@dataclass(frozen=True, slots=True)
class OwnerHealthIssue:
    """An open issue with its occurrences inside the trailing window."""

    id: str
    name: str
    domain: str
    category: str
    status: str
    occurrences: list[OwnerHealthOccurrence]


@dataclass(frozen=True, slots=True)
class OwnerHealthSummary:
    """The owner's own open issues and recent occurrences.

    Owner-only by construction: every statement filters ``user_id == owner_id``
    and no access grant or ``resolve_health_profile`` path is consulted. Shared
    profiles are a UI surface; the Assistant answers about the user's own body.
    """

    as_of: date
    window_start: date
    window_days: int
    issues: list[OwnerHealthIssue]


async def owner_summary(
    db: AsyncSession, owner_id: str, *, as_of: date, window_days: int = 30
) -> OwnerHealthSummary:
    """Open issues plus their occurrences in the trailing window, owner-only.

    Reuses ``merged_issue_ids`` so an occurrence recorded on an issue that was
    later merged still counts under its canonical issue, and reads only open,
    unmerged issues. A ``start_date`` on/before ``as_of`` keeps a future-dated
    record from leaking in; the coalesced end date makes a multi-day occurrence
    count while it overlaps the window.
    """
    window_start = as_of - timedelta(days=window_days)
    issues = list(
        (
            await db.execute(
                select(HealthIssue)
                .where(
                    HealthIssue.user_id == owner_id,
                    HealthIssue.status == "open",
                    HealthIssue.merged_into_id.is_(None),
                    HealthIssue.deleted_at.is_(None),
                )
                .order_by(HealthIssue.display_name.asc(), HealthIssue.id.asc())
            )
        )
        .scalars()
        .all()
    )
    reads: list[OwnerHealthIssue] = []
    for issue in issues:
        issue_ids = await merged_issue_ids(db, owner_id, issue.id)
        occurrences = list(
            (
                await db.execute(
                    select(HealthOccurrence)
                    .where(
                        HealthOccurrence.user_id == owner_id,
                        HealthOccurrence.issue_id.in_(issue_ids),
                        HealthOccurrence.start_date <= as_of,
                        func.coalesce(HealthOccurrence.end_date, HealthOccurrence.start_date)
                        >= window_start,
                    )
                    .order_by(HealthOccurrence.start_date.desc(), HealthOccurrence.id.desc())
                )
            )
            .scalars()
            .all()
        )
        reads.append(
            OwnerHealthIssue(
                id=issue.id,
                name=issue.display_name,
                domain=issue.domain,
                category=issue.primary_category,
                status=issue.status,
                occurrences=[
                    OwnerHealthOccurrence(
                        start_date=occurrence.start_date,
                        end_date=occurrence.end_date,
                        severity=occurrence.severity,
                    )
                    for occurrence in occurrences
                ],
            )
        )
    return OwnerHealthSummary(
        as_of=as_of, window_start=window_start, window_days=window_days, issues=reads
    )


# --- The Assistant's one health write (#555 T10, ADR-0062) -------------------


@dataclass(frozen=True)
class LoggedEpisode:
    """What ``log_owner_episode`` did, enough for a receipt and its undo.

    ``review_candidate`` set means nothing was written: the name is close to one
    open issue and the owner must say whether it is that issue or a new one.
    """

    issue: HealthIssue | None
    occurrence: HealthOccurrence | None
    created_issue_id: str | None
    merge_id: str | None
    review_candidate: HealthIssue | None


async def log_owner_episode(
    db: AsyncSession, owner_id: str, payload: HealthOccurrenceCreate
) -> LoggedEpisode:
    """Record an episode on the owner's own record through the quick-add path.

    Owner-only: the owner is also the actor, so no shared-profile grant is
    consulted and nothing reaches another user's record. Matching (exact, alias,
    similarity, auto-merge, review) is ``create_occurrence``'s, unchanged.
    """
    before = set(
        (await db.execute(select(HealthIssue.id).where(HealthIssue.user_id == owner_id))).scalars()
    )
    result = await create_occurrence(db, owner_id=owner_id, actor_id=owner_id, payload=payload)
    if result.review_candidate is not None:
        return LoggedEpisode(None, None, None, None, result.review_candidate)
    occurrence = result.occurrence
    created = occurrence.issue_id if occurrence.issue_id not in before else None
    merge_id = getattr(result.merge, "id", None)
    return LoggedEpisode(result.issue, occurrence, created, merge_id, None)


async def undo_owner_episode(
    db: AsyncSession,
    owner_id: str,
    *,
    occurrence_id: str,
    created_issue_id: str | None = None,
    merge_id: str | None = None,
) -> bool:
    """Reverse ``log_owner_episode``: delete the episode, and the issue it created.

    An auto-merge is reversed first when it still can be (merges reverse newest
    first), so the episode is no longer behind a merged issue. Like journal undo,
    an episode still behind a merged issue is kept. The created issue goes only
    when nothing else hangs off it (no other episode, no issue merged into it),
    even if the episode was already deleted on the page. Returns ``False`` when
    nothing was changed.
    """
    from app.domains.health.merges import reverse_merge

    removed = False
    occurrence = await db.get(HealthOccurrence, occurrence_id)
    if occurrence is not None and occurrence.user_id == owner_id:
        if merge_id is not None:
            merge = await db.get(HealthIssueMerge, merge_id)
            if merge is not None and merge.user_id == owner_id and merge.reversed_at is None:
                try:
                    async with db.begin_nested():
                        await reverse_merge(db, owner_id, merge_id)
                except (LookupError, ValueError):
                    pass  # a later merge or edit; the guard below decides
        try:
            await delete_occurrence(db, owner_id=owner_id, occurrence_id=occurrence_id)
        except CannotWriteThroughMergedIssueError:
            # Still behind a merge. When it is this log's own auto-merge (the
            # issue exists only for this episode), remove the episode anyway;
            # otherwise the owner merged it since, so keep it like journal undo.
            if merge_id is None or occurrence.issue_id != created_issue_id:
                return False
            await delete_occurrence_attachments(db, owner_id, occurrence.id)
            await db.delete(occurrence)
            await db.flush()
            write_effect(EffectResource.health)
        removed = True
    if created_issue_id is None:
        return removed
    issue = await db.get(HealthIssue, created_issue_id)
    if issue is None or issue.user_id != owner_id:
        return removed
    still_used = await db.scalar(
        select(func.count())
        .select_from(HealthOccurrence)
        .where(HealthOccurrence.issue_id == issue.id)
    ) or await db.scalar(
        select(func.count()).select_from(HealthIssue).where(HealthIssue.merged_into_id == issue.id)
    )
    if still_used or issue.merged_into_id:
        return removed
    await db.execute(delete(HealthIssueAlias).where(HealthIssueAlias.issue_id == issue.id))
    await db.execute(
        delete(HealthIssueMerge).where(
            (HealthIssueMerge.source_issue_id == issue.id)
            | (HealthIssueMerge.destination_issue_id == issue.id)
        )
    )
    await db.delete(issue)
    await db.flush()
    write_effect(EffectResource.health)
    return True
