from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.core.time import today
from app.domains.health.access import resolve_health_profile
from app.domains.health.attachments import update_attachment_metadata
from app.domains.health.constants import CATEGORIES_BY_DOMAIN, HEALTH_DOMAINS
from app.domains.health.occurrences import find_exact_issue, list_timeline, set_issue_status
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
    HealthTimelineItem,
)
from app.domains.health.service import (
    CannotWriteThroughMergedIssueError,
    InvalidDateRangeError,
    can_view_period,
    create_occurrence,
    delete_issue,
    delete_occurrence,
    get_issue_detail,
    list_issues,
    restore_issue,
    serialize_occurrence,
    update_issue,
    update_occurrence,
)
from app.domains.health.similarity import extract_health_quick_add

router = APIRouter(prefix="/api/health", tags=["health"])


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
    await db.commit()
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
        result = await create_occurrence(
            db, owner_id=owner.id, actor_id=current_user.id, payload=payload
        )
    except LookupError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Issue or attachment not found",
        ) from None
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    await db.commit()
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
    return {
        "status": "saved",
        "issue": HealthIssueResponse.model_validate(issue),
        "occurrence": await serialize_occurrence(db, occurrence),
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
    try:
        occurrence = await update_occurrence(
            db, owner_id=owner.id, occurrence_id=occurrence_id, payload=payload
        )
    except LookupError:
        not_found("Occurrence not found")
    except CannotWriteThroughMergedIssueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except InvalidDateRangeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    await db.commit()
    return await serialize_occurrence(db, occurrence, shared=owner.id != current_user.id)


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
    try:
        await delete_occurrence(db, owner_id=owner.id, occurrence_id=occurrence_id)
    except LookupError:
        not_found("Occurrence not found")
    except CannotWriteThroughMergedIssueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    await db.commit()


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
    try:
        issue = await update_issue(db, owner_id=owner.id, issue_id=issue_id, payload=payload)
    except LookupError:
        not_found("Issue not found")
    except CannotWriteThroughMergedIssueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    await db.commit()
    return HealthIssueResponse.model_validate(issue)


@router.delete("/issues/{issue_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_issue_route(
    issue_id: str,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Soft-delete a condition: hidden everywhere, its episodes kept for Undo."""
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_records")
        await delete_issue(db, owner_id=owner.id, issue_id=issue_id)
    except LookupError:
        not_found("Issue not found")
    except CannotWriteThroughMergedIssueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    await db.commit()


@router.post("/issues/{issue_id}/restore", response_model=HealthIssueResponse)
async def restore_issue_route(
    issue_id: str,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        owner = await resolve_health_profile(db, current_user.id, profile_user_id, "manage_records")
        issue = await restore_issue(db, owner_id=owner.id, issue_id=issue_id)
    except LookupError:
        not_found("Issue not found")
    await db.commit()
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
    include_period_overlap = await can_view_period(db, current_user.id, owner.id)
    return await list_issues(
        db,
        owner_id=owner.id,
        domain=domain,
        date_from=date_from,
        date_to=date_to,
        category=category,
        status=issue_status,
        include_period_overlap=include_period_overlap,
    )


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
    await db.commit()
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
    await db.commit()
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
    include_period_data = await can_view_period(db, current_user.id, owner.id)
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
    try:
        return await get_issue_detail(
            db,
            owner_id=owner.id,
            issue_id=issue_id,
            date_from=date_from,
            date_to=date_to,
            include_period_overlap=await can_view_period(db, current_user.id, owner.id),
            shared=owner.id != current_user.id,
        )
    except LookupError:
        not_found("Issue not found")
    except InvalidDateRangeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
