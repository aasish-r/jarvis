import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.comments import service, storage
from app.domains.comments.schemas import (
    CommentCreateRequest,
    CommentResponse,
    CommentUpdateRequest,
    SignUploadRequest,
    SignUploadResponse,
    ViewUrlResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["comments"])


def _to_response(c) -> CommentResponse:
    return CommentResponse.model_validate(c)


@router.get("/tasks/{task_id}/comments", response_model=list[CommentResponse])
async def list_comments(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        rows = await service.list_comments_for_task(db, current_user.id, task_id)
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Task not found") from err
    return [_to_response(c) for c in rows]


@router.post("/tasks/{task_id}/comments", response_model=CommentResponse)
async def create_comment(
    task_id: str,
    payload: CommentCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        c = await service.create_comment(
            db,
            current_user.id,
            task_id,
            body=payload.body,
            source="web",
            attachment_ids=payload.attachment_ids,
        )
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Task or attachment not found") from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    return _to_response(c)


@router.patch("/comments/{comment_id}", response_model=CommentResponse)
async def update_comment(
    comment_id: str,
    payload: CommentUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        c = await service.update_comment(db, current_user.id, comment_id, payload.body)
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Comment not found") from err
    return _to_response(c)


@router.delete("/comments/{comment_id}")
async def delete_comment(
    comment_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        await service.delete_comment(db, current_user.id, comment_id)
    except LookupError as err:
        raise HTTPException(status_code=404, detail="Comment not found") from err
    return {"ok": True}


@router.post("/comments/attachments/sign-upload", response_model=SignUploadResponse)
async def sign_upload(
    payload: SignUploadRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        a = await service.register_attachment_for_upload(
            db,
            current_user.id,
            filename=payload.filename,
            mime_type=payload.mime_type,
            size_bytes=payload.size_bytes,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    signed = storage.sign_upload_url(gcs_object=a.gcs_object, mime_type=a.mime_type)
    return SignUploadResponse(
        attachment_id=a.id,
        upload_url=signed["url"],
        gcs_object=a.gcs_object,
        expires_at=signed["expires_at"],
    )


@router.post("/comments/attachments/{attachment_id}/finalize")
async def finalize_attachment(
    attachment_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        a = await service.finalize_attachment(db, current_user.id, attachment_id)
    except LookupError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    return {"ok": True, "id": a.id, "size_bytes": a.size_bytes, "mime_type": a.mime_type}


@router.get("/comments/attachments/{attachment_id}/view-url", response_model=ViewUrlResponse)
async def attachment_view_url(
    attachment_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import select

    from app.domains.comments.models import CommentAttachment

    result = await db.execute(
        select(CommentAttachment).where(
            CommentAttachment.id == attachment_id,
            CommentAttachment.user_id == current_user.id,
        )
    )
    a = result.scalar_one_or_none()
    if a is None:
        raise HTTPException(status_code=404, detail="Attachment not found")
    signed = storage.sign_view_url(gcs_object=a.gcs_object)
    return ViewUrlResponse(url=signed["url"], expires_at=signed["expires_at"])
