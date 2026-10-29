from datetime import datetime

from pydantic import BaseModel


class CommentAttachmentResponse(BaseModel):
    id: str
    mime_type: str
    width: int | None
    height: int | None
    size_bytes: int | None

    model_config = {"from_attributes": True}


class CommentResponse(BaseModel):
    id: str
    #: Exactly one of task_id/note_id is set — the comment's single parent.
    task_id: str | None = None
    note_id: str | None = None
    body: str | None
    source: str
    ai_confidence: float | None
    created_at: datetime
    updated_at: datetime
    attachments: list[CommentAttachmentResponse] = []

    model_config = {"from_attributes": True}


class CommentCreateRequest(BaseModel):
    body: str | None = None
    attachment_ids: list[str] = []


class CommentUpdateRequest(BaseModel):
    body: str


class SignUploadRequest(BaseModel):
    filename: str
    mime_type: str
    size_bytes: int


class SignUploadResponse(BaseModel):
    attachment_id: str
    upload_url: str
    gcs_object: str
    expires_at: datetime


class ViewUrlResponse(BaseModel):
    url: str
    expires_at: datetime
