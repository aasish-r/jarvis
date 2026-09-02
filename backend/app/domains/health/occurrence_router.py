from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.core.time import today
from app.domains.health.access import (
    active_grant,
    resolve_health_profile,
    resolve_period_profile,
)
from app.domains.health.attachments import (
    claim_attachments,
    delete_occurrence_attachments,
    update_attachment_metadata,
)
from app.domains.health.constants import CATEGORIES_BY_DOMAIN, HEALTH_DOMAINS, normalize_issue_name
from app.domains.health.models import HealthIssue, HealthOccurrence, HealthOccurrenceAttachment
from app.domains.health.occurrences import (
    find_exact_issue,
    list_timeline,
    merged_issue_ids,
    resolve_quick_add,
    set_issue_status,
    summarize_issue,
)
from app.domains.health.schemas import (
    HealthAttachmentPatch,
    HealthAttachmentResponse,
    HealthIssueDetail,
    HealthIssuePatch,
    HealthIssueResponse,
    HealthIssueSummary,
    HealthOccurrenceCreate,
    HealthOccurrenceResponse,
    HealthOccurrenceUpdate,
    HealthPeriodTimelineItem,
    HealthQuickAddExtraction,
    HealthQuickAddExtractionRequest,
    HealthRecordAuthor,
    HealthTimelineItem,
)
from app.domains.health.similarity import extract_health_quick_add

router = APIRouter(prefix="/api/health", tags=["health"])


async def occurrence_response(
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


async def _can_view_period(db: AsyncSession, actor_id: str, owner_id: str) -> bool:
    if actor_id == owner_id:
        return True
    try:
        await resolve_period_profile(db, actor_id, owner_id, "view")
    except LookupError:
        return False
    return True


def not_found(detail: str = "Not found"):
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


@router.post("/occurrences/extract", response_model=HealthQuickAddExtraction)
async def extract_occurrence_route(
    payload: HealthQuickAddExtractionRequest,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "add")
    except LookupError:
        not_found("Health profile not found")
    extracted = HealthQuickAddExtraction.model_validate(
        await extract_health_quick_add(
            payload.domain, payload.text, observed_on=await today(db, owner.id)
        )
    )
    if extracted.category not in CATEGORIES_BY_DOMAIN[payload.domain]:
        return extracted.model_copy(update={"category": None})
    return extracted


@router.patch(
    "/occurrence-attachments/{attachment_link_id}", response_model=HealthAttachmentResponse
)
async def patch_attachment_route(
    attachment_link_id: str,
    payload: HealthAttachmentPatch,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if profile_user_id is not None:
        not_found("Health profile not found")
    try:
        attachment = await update_attachment_metadata(
            db,
            current_user.id,
            attachment_link_id,
            caption=payload.caption,
            body_area_note=payload.body_area_note,
        )
    except LookupError:
        not_found("Attachment not found")
    return HealthAttachmentResponse.model_validate(attachment)


@router.post("/occurrences", status_code=status.HTTP_201_CREATED)
async def create_occurrence_route(
    payload: HealthOccurrenceCreate,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    response: Response = None,
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "add")
    except LookupError:
        not_found("Health profile not found")
    try:
        if profile_user_id is not None and payload.attachment_ids:
            not_found("Attachment not found")
        async with db.begin_nested():
            grant = await active_grant(db, owner.id, current_user.id)
            result = await resolve_quick_add(
                db,
                owner.id,
                payload,
                recorded_by_user_id=current_user.id,
                allow_merge=owner.id == current_user.id
                or (grant is not None and grant.role == "manager"),
            )
            if result.review_candidate is not None:
                response.status_code = status.HTTP_200_OK
                return {
                    "status": "review",
                    "candidate": {
                        "id": result.review_candidate.id,
                        "display_name": result.review_candidate.display_name,
                    },
                }
            issue, occurrence = result.issue, result.occurrence
            await claim_attachments(db, current_user.id, occurrence.id, payload.attachment_ids)
    except LookupError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Issue or attachment not found",
        ) from None
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return {
        "status": "saved",
        "issue": HealthIssueResponse.model_validate(issue),
        "occurrence": await occurrence_response(db, occurrence),
        "merge": result.merge,
    }


@router.patch("/occurrences/{occurrence_id}", response_model=HealthOccurrenceResponse)
async def patch_occurrence_route(
    occurrence_id: str,
    payload: HealthOccurrenceUpdate,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_records")
    except LookupError:
        not_found("Occurrence not found")
    occurrence = await db.get(HealthOccurrence, occurrence_id)
    if occurrence is None or occurrence.user_id != owner.id:
        not_found("Occurrence not found")
    issue = await db.get(HealthIssue, occurrence.issue_id)
    if issue.merged_into_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Cannot write through a merged issue"
        )
    values = payload.model_dump(exclude_unset=True)
    start_date = values.get("start_date", occurrence.start_date)
    end_date = values.get("end_date", occurrence.end_date)
    if end_date and end_date < start_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid date range"
        )
    for key, value in values.items():
        setattr(occurrence, key, value)
    await db.flush()
    await db.refresh(occurrence)
    return await occurrence_response(db, occurrence, shared=owner.id != current_user.id)


@router.delete("/occurrences/{occurrence_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_occurrence_route(
    occurrence_id: str,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_records")
    except LookupError:
        not_found("Occurrence not found")
    occurrence = await db.get(HealthOccurrence, occurrence_id)
    if occurrence is None or occurrence.user_id != owner.id:
        not_found("Occurrence not found")
    issue = await db.get(HealthIssue, occurrence.issue_id)
    if issue.merged_into_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Cannot write through a merged issue"
        )
    await delete_occurrence_attachments(db, owner.id, occurrence.id)
    await db.delete(occurrence)
    await db.flush()


@router.patch("/issues/{issue_id}", response_model=HealthIssueResponse)
async def patch_issue_route(
    issue_id: str,
    payload: HealthIssuePatch,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_records")
    except LookupError:
        not_found("Issue not found")
    issue = await db.get(HealthIssue, issue_id)
    if issue is None or issue.user_id != owner.id:
        not_found("Issue not found")
    if issue.merged_into_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Cannot write through a merged issue"
        )
    values = payload.model_dump(exclude_unset=True)
    if "display_name" in values:
        issue.display_name = values["display_name"]
        issue.normalized_name = normalize_issue_name(values["display_name"])
    if "primary_category" in values:
        issue.primary_category = values["primary_category"]
    await db.flush()
    return HealthIssueResponse.model_validate(issue)


@router.get("/issues/match", response_model=list[HealthIssueResponse])
async def match_issues_route(
    domain: str,
    name: str,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if domain not in HEALTH_DOMAINS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid health domain"
        )
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "view")
        issue = await find_exact_issue(db, owner.id, domain, name)
    except LookupError:
        not_found("Health profile not found")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return [HealthIssueResponse.model_validate(issue)] if issue else []


@router.get("/issues", response_model=list[HealthIssueSummary])
async def list_issues_route(
    domain: str,
    date_from: date | None = None,
    date_to: date | None = None,
    category: str | None = None,
    issue_status: Literal["open", "resolved", "all"] = Query(default="open", alias="status"),
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if domain not in HEALTH_DOMAINS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid filter"
        )
    if date_from and date_to and date_to < date_from:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid date range"
        )
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "view")
    except LookupError:
        not_found("Health profile not found")
    statement = select(HealthIssue).where(
        HealthIssue.user_id == owner.id,
        HealthIssue.domain == domain,
        HealthIssue.merged_into_id.is_(None),
    )
    if category:
        statement = statement.where(HealthIssue.primary_category == category)
    if issue_status != "all":
        statement = statement.where(HealthIssue.status == issue_status)
    issues = (await db.execute(statement)).scalars().all()
    include_period_overlap = await _can_view_period(db, current_user.id, owner.id)
    summaries = [
        await summarize_issue(
            db,
            owner.id,
            issue,
            date_from,
            date_to,
            include_period_overlap=include_period_overlap,
        )
        for issue in issues
    ]
    return [summary for summary in summaries if summary.reported_day_count]


@router.post("/issues/{issue_id}/resolve", response_model=HealthIssueResponse)
async def resolve_issue_route(
    issue_id: str,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_records")
        issue = await set_issue_status(
            db, owner.id, issue_id, "resolved", await today(db, owner.id)
        )
    except LookupError:
        not_found("Issue not found")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return HealthIssueResponse.model_validate(issue)


@router.post("/issues/{issue_id}/reopen", response_model=HealthIssueResponse)
async def reopen_issue_route(
    issue_id: str,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_records")
        issue = await set_issue_status(db, owner.id, issue_id, "open", None)
    except LookupError:
        not_found("Issue not found")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return HealthIssueResponse.model_validate(issue)


@router.get("/timeline", response_model=list[HealthTimelineItem | HealthPeriodTimelineItem])
async def timeline_route(
    date_from: date | None = None,
    date_to: date | None = None,
    issue_status: Literal["open", "resolved"] = Query(default="open", alias="status"),
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if date_from and date_to and date_to < date_from:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid date range"
        )
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "view")
    except LookupError:
        not_found("Health profile not found")
    include_period_data = await _can_view_period(db, current_user.id, owner.id)
    return await list_timeline(
        db,
        owner.id,
        date_from,
        date_to,
        status=issue_status,
        include_period_data=include_period_data,
    )


@router.get("/issues/{issue_id}", response_model=HealthIssueDetail)
async def get_issue_route(
    issue_id: str,
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "view")
    except LookupError:
        not_found("Issue not found")
    issue = await db.get(HealthIssue, issue_id)
    if issue is None or issue.user_id != owner.id:
        not_found("Issue not found")
    if date_from and date_to and date_to < date_from:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid date range"
        )
    shared = owner.id != current_user.id
    include_period_overlap = await _can_view_period(db, current_user.id, owner.id)
    summary = await summarize_issue(
        db, owner.id, issue, date_from, date_to, include_period_overlap=include_period_overlap
    )
    issue_ids = await merged_issue_ids(db, owner.id, issue.id)
    occurrences = (
        (
            await db.execute(
                select(HealthOccurrence).where(
                    HealthOccurrence.user_id == owner.id,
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
                await occurrence_response(db, item, shared=shared) for item in occurrences
            ]
        }
    )
