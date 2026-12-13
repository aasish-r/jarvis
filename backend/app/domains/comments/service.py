import logging
import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.comments import storage
from app.domains.comments.models import CommentAttachment, TaskComment
from app.domains.health.models import HealthOccurrenceAttachment
from app.domains.notes.models import Note
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


async def _ensure_task_owned(db: AsyncSession, user_id: str, task_id: str) -> Task:
    result = await db.execute(select(Task).where(Task.id == task_id, Task.user_id == user_id))
    task = result.scalar_one_or_none()
    if task is None:
        raise LookupError(f"Task not found: {task_id}")
    return task


async def _ensure_note_owned(db: AsyncSession, user_id: str, note_id: str) -> Note:
    result = await db.execute(
        select(Note).where(Note.id == note_id, Note.user_id == user_id, Note.deleted_at.is_(None))
    )
    note = result.scalar_one_or_none()
    if note is None:
        raise LookupError(f"Note not found: {note_id}")
    return note


def _validate_parent(task_id: str | None, note_id: str | None) -> None:
    """A comment attaches to exactly one parent: a task or a note."""
    if (task_id is None) == (note_id is None):
        raise ValueError("Comment must have exactly one parent: task_id or note_id")


async def list_comments(
    db: AsyncSession,
    user_id: str,
    *,
    task_id: str | None = None,
    note_id: str | None = None,
) -> list[TaskComment]:
    """List a parent's comments oldest-first, checking the parent is owned."""
    _validate_parent(task_id, note_id)
    if task_id is not None:
        await _ensure_task_owned(db, user_id, task_id)
        stmt = select(TaskComment).where(
            TaskComment.task_id == task_id, TaskComment.user_id == user_id
        )
    else:
        await _ensure_note_owned(db, user_id, note_id)
        stmt = select(TaskComment).where(
            TaskComment.note_id == note_id, TaskComment.user_id == user_id
        )
    result = await db.execute(stmt.order_by(TaskComment.created_at.asc()))
    return list(result.scalars().all())


async def list_comments_for_task(db: AsyncSession, user_id: str, task_id: str) -> list[TaskComment]:
    """Task-only read kept for callers written before the note parent existed."""
    return await list_comments(db, user_id, task_id=task_id)


async def create_comment(
    db: AsyncSession,
    user_id: str,
    *legacy_task_id: str,
    body: str | None,
    attachment_ids: list[str],
    source: str = "web",
    task_id: str | None = None,
    note_id: str | None = None,
    source_message_id: str | None = None,
    ai_confidence: float | None = None,
) -> TaskComment:
    """Create a comment attached to exactly one parent (a task or a note).

    ``*legacy_task_id`` keeps the task action materializer's pre-split positional
    call (``create_comment(db, user_id, task_id, ...)``) working; new callers pass
    ``task_id=``/``note_id=`` by keyword.
    """
    if legacy_task_id:
        if len(legacy_task_id) > 1:
            raise TypeError("create_comment accepts at most one positional task id")
        if task_id is not None:
            raise TypeError("task_id passed both positionally and by keyword")
        task_id = legacy_task_id[0]

    if not body and not attachment_ids:
        raise ValueError("Comment must have body or attachments")

    _validate_parent(task_id, note_id)
    if task_id is not None:
        await _ensure_task_owned(db, user_id, task_id)
    else:
        await _ensure_note_owned(db, user_id, note_id)

    c = TaskComment(
        user_id=user_id,
        task_id=task_id,
        note_id=note_id,
        body=body,
        source=source,
        source_message_id=source_message_id,
        ai_confidence=ai_confidence,
    )
    db.add(c)
    await db.flush()

    if attachment_ids:
        result = await db.execute(
            select(CommentAttachment).where(
                CommentAttachment.id.in_(attachment_ids),
                CommentAttachment.user_id == user_id,
                CommentAttachment.comment_id.is_(None),
                ~CommentAttachment.id.in_(select(HealthOccurrenceAttachment.attachment_id)),
            )
        )
        rows = list(result.scalars().all())
        if len(rows) != len(attachment_ids):
            raise LookupError("One or more attachments not found or already attached")
        for a in rows:
            a.comment_id = c.id
        await db.flush()

    await db.refresh(c)
    write_effect(EffectResource.comments)
    logger.info(
        "Comment created id=%s task=%s note=%s user=%s source=%s",
        c.id,
        task_id,
        note_id,
        user_id,
        source,
    )
    return c


async def update_comment(db: AsyncSession, user_id: str, comment_id: str, body: str) -> TaskComment:
    result = await db.execute(
        select(TaskComment).where(TaskComment.id == comment_id, TaskComment.user_id == user_id)
    )
    c = result.scalar_one_or_none()
    if c is None:
        raise LookupError(f"Comment not found: {comment_id}")
    c.body = body
    await db.flush()
    await db.refresh(c)
    write_effect(EffectResource.comments)
    return c


async def delete_comment(db: AsyncSession, user_id: str, comment_id: str) -> None:
    result = await db.execute(
        select(TaskComment).where(TaskComment.id == comment_id, TaskComment.user_id == user_id)
    )
    c = result.scalar_one_or_none()
    if c is None:
        raise LookupError(f"Comment not found: {comment_id}")

    a_result = await db.execute(
        select(CommentAttachment).where(CommentAttachment.comment_id == comment_id)
    )
    for a in a_result.scalars().all():
        try:
            storage.delete_object(a.gcs_object)
        except Exception:
            logger.warning("GCS delete failed object=%s", a.gcs_object, exc_info=True)
        await db.delete(a)

    await db.delete(c)
    await db.flush()
    write_effect(EffectResource.comments)


async def delete_comments_for_notes(db: AsyncSession, user_id: str, note_ids: list[str]) -> None:
    """Delete every comment (and its attachments) on the given notes.

    SQLite does not enforce ``ON DELETE CASCADE``, so deleting a note must call
    this itself or its comments and attachments are orphaned. GCS objects are
    removed best-effort, as in ``delete_comment``. Declares no Effect: the
    caller's note delete already declares ``notes``.
    """
    if not note_ids:
        return
    ids = (
        (
            await db.execute(
                select(TaskComment.id).where(
                    TaskComment.note_id.in_(note_ids), TaskComment.user_id == user_id
                )
            )
        )
        .scalars()
        .all()
    )
    if not ids:
        return
    objects = (
        (
            await db.execute(
                select(CommentAttachment.gcs_object).where(CommentAttachment.comment_id.in_(ids))
            )
        )
        .scalars()
        .all()
    )
    for obj in objects:
        try:
            storage.delete_object(obj)
        except Exception:
            logger.warning("GCS delete failed object=%s", obj, exc_info=True)
    await db.execute(delete(CommentAttachment).where(CommentAttachment.comment_id.in_(ids)))
    await db.execute(delete(TaskComment).where(TaskComment.id.in_(ids)))
    await db.flush()


async def register_attachment_for_upload(
    db: AsyncSession,
    user_id: str,
    *,
    filename: str,
    mime_type: str,
    size_bytes: int,
) -> CommentAttachment:
    """Reserve an attachment row + its GCS object key. Browser PUTs to the signed URL,
    then calls finalize. The row is keyed on its own id (no comment yet).
    """
    if size_bytes > 25 * 1024 * 1024:  # 25 MB hard cap
        raise ValueError("Attachment too large")

    a_id = str(uuid.uuid4())
    ext = (filename.rsplit(".", 1)[-1] or "bin").lower()[:8]
    gcs_object = f"users/{user_id}/comments/{a_id}/{uuid.uuid4()}.{ext}"

    a = CommentAttachment(
        id=a_id,
        user_id=user_id,
        comment_id=None,
        gcs_object=gcs_object,
        mime_type=mime_type,
        size_bytes=size_bytes,
        uploaded=False,
    )
    db.add(a)
    await db.flush()
    write_effect(EffectResource.comments)
    return a


async def finalize_attachment(
    db: AsyncSession, user_id: str, attachment_id: str
) -> CommentAttachment:
    result = await db.execute(
        select(CommentAttachment).where(
            CommentAttachment.id == attachment_id,
            CommentAttachment.user_id == user_id,
        )
    )
    a = result.scalar_one_or_none()
    if a is None:
        raise LookupError(f"Attachment not found: {attachment_id}")

    stat = storage.stat_object(a.gcs_object)
    if stat is None:
        raise LookupError("Object not found in GCS — upload likely failed")

    a.size_bytes = stat["size_bytes"]
    if stat.get("mime_type"):
        a.mime_type = stat["mime_type"]
    a.uploaded = True
    await db.flush()
    await db.refresh(a)
    write_effect(EffectResource.comments)
    return a


async def create_detached_attachment(
    db: AsyncSession,
    user_id: str,
    *,
    id: str | None = None,
    gcs_object: str,
    mime_type: str,
    size_bytes: int,
) -> CommentAttachment:
    """Create an uploaded CommentAttachment row not yet attached to a comment.

    The attachment is created detached (comment_id=None) and marked uploaded —
    bytes are already in GCS by the time this is called. Callers may pass a
    pre-generated ``id`` so an external object path matches the row.
    """
    kwargs = {} if id is None else {"id": id}
    a = CommentAttachment(
        user_id=user_id,
        comment_id=None,
        gcs_object=gcs_object,
        mime_type=mime_type,
        size_bytes=size_bytes,
        uploaded=True,
        **kwargs,
    )
    db.add(a)
    await db.flush()
    write_effect(EffectResource.comments)
    return a


async def get_attachment_for_view(
    db: AsyncSession, user_id: str, attachment_id: str
) -> CommentAttachment:
    """Look up an attachment by id, scoped to user_id. Used by the view-URL endpoint."""
    result = await db.execute(
        select(CommentAttachment).where(
            CommentAttachment.id == attachment_id,
            CommentAttachment.user_id == user_id,
        )
    )
    a = result.scalar_one_or_none()
    if a is None:
        raise LookupError(f"Attachment not found: {attachment_id}")
    return a
