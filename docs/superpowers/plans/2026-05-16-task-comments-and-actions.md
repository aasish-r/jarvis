# Task Comments & Generic Telegram Task Actions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add text+image comments to tasks (web + Telegram) and generalize the Telegram pipeline to a unified `task_action` extraction (`comment | complete | skip | defer | schedule`) with a deterministic reply-to-task fast path.

**Architecture:** New `app/domains/comments/` domain holds the data model + REST + GCS storage wrapper. Browser uploads images directly to a private GCS bucket via signed URLs (sign → PUT → finalize). Telegram extends `TelegramMessage` to receive photos and replies; a new `task_outbound_messages` table maps `(chat_id, message_id) → task_id` so replies dispatch deterministically. A new `app/domains/tasks/actions.py` module dispatches a unified `task_action` payload to the existing tasks service functions, writing an `ai_audit_logs` row per dispatch. Free-form ambiguous AI actions stage in `pending_telegram_actions` and surface as inline-keyboard buttons.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy async, Alembic, pytest. React 19, TypeScript, Vite, Vitest + RTL. `google-cloud-storage` (new dep). Telegram Bot API.

**Spec:** `docs/superpowers/specs/2026-05-16-task-comments-and-actions-design.md`

---

## File Structure

### Backend — created
- `app/domains/comments/__init__.py`
- `app/domains/comments/models.py` — `TaskComment`, `CommentAttachment`
- `app/domains/comments/schemas.py` — request/response Pydantic
- `app/domains/comments/service.py` — CRUD; ownership checks
- `app/domains/comments/router.py` — REST endpoints
- `app/domains/comments/storage.py` — GCS client wrapper (signed URLs, stat, delete, stream upload)
- `app/domains/tasks/actions.py` — `apply_task_action` dispatcher + `ACTION_HANDLERS`
- `app/domains/telegram/outbound_messages.py` — service for `task_outbound_messages` table
- `app/domains/telegram/pending_actions.py` — service for `pending_telegram_actions` table
- `app/domains/telegram/photo_ingest.py` — fetch photo from Telegram, stream to GCS
- `alembic/versions/<rev>_task_comments_and_actions.py` — migration for the 4 new tables
- `tests/domains/test_comments_service.py`
- `tests/domains/test_comments_router.py`
- `tests/domains/test_task_actions.py`
- `tests/domains/test_telegram_outbound_messages.py`
- `tests/domains/test_telegram_pending_actions.py`
- `tests/test_telegram_inbound_actions.py`
- `tests/conftest_storage.py` — fake GCS storage fixture (importable from tests)

### Backend — modified
- `app/config.py` — add `gcs_comments_bucket` setting
- `app/main.py` — register `comments` router
- `app/domains/tasks/schemas.py` — add `comment_count` to `TaskResponse`
- `app/domains/tasks/service.py` — populate `comment_count` in list/get
- `app/ai/schemas.py` — add `TaskAction` and include in `ExtractedItem` flow
- `app/ai/prompts.py` — extend extraction prompt with active-task list + task_action examples
- `app/domains/telegram/schemas.py` — add `photo`, `caption`, `reply_to_message` to `TelegramMessage`
- `app/domains/telegram/client.py` — `get_file` method, `send_message` returns full message dict
- `app/domains/telegram/inbound.py` — pipeline: reply fast path → free-form path
- `app/domains/telegram/router.py` — record outbound `(chat_id, message_id) → task_id` after task-related sends; route reply messages and `act:` callbacks
- `app/domains/suggestions/service.py` — add `task_action` entry to `MATERIALIZE_MAP` that delegates to `apply_task_action`
- `pyproject.toml` — add `google-cloud-storage>=2.18.0`
- `tests/conftest.py` — import comments models; install fake-GCS fixture

### Frontend — created
- `src/api/comments.ts` — typed wrappers over the new endpoints
- `src/components/CommentThread.tsx`
- `src/components/CommentComposer.tsx`
- `src/components/CommentBubble.tsx`
- `src/components/AttachmentThumb.tsx`
- `src/components/AttachmentLightbox.tsx`
- `src/__tests__/components/CommentThread.test.tsx`
- `src/__tests__/components/CommentComposer.test.tsx`

### Frontend — modified
- `src/types/api.ts` — `Task.comment_count`, `Comment`, `CommentAttachment` types
- `src/components/TaskDetailModal.tsx` — embed `CommentThread`
- `src/components/TaskCard.tsx` — comment count chip
- `src/__tests__/components/TaskCard.test.tsx` — chip test (if file exists; otherwise create)

---

## Conventions used in this plan

- All backend routes start with `/api/...` to match existing patterns (see `tasks/router.py`).
- All DB rows scope by `user_id`; ownership checks in `service.py`, never the router.
- Tests use the existing `db`, `sample_user`, `client` fixtures from `tests/conftest.py`. Make a JWT for `sample_user` via the existing `auth_token` helper if one exists; if not, hit `/api/auth/login` in the test (see `tests/test_auth.py`).
- Migration filename: `alembic revision --autogenerate -m "task comments and actions"` then rename if needed.
- Commits are conventional: `feat(comments): ...`, `feat(telegram): ...`, `refactor(tasks): ...`, etc.

---

# Phase 1 — Comments domain (data + service)

## Task 1: Add config setting for GCS bucket

**Files:**
- Modify: `backend/app/config.py`

- [ ] **Step 1: Add the setting**

```python
# In Settings class, after usda_api_key:
    gcs_comments_bucket: str = ""
```

- [ ] **Step 2: Verify**

Run: `cd backend && python -c "from app.config import settings; print(settings.gcs_comments_bucket)"`
Expected: prints empty string (no error).

- [ ] **Step 3: Commit**

```bash
git add backend/app/config.py
git commit -m "feat(config): add gcs_comments_bucket setting"
```

---

## Task 2: Add `google-cloud-storage` dependency

**Files:**
- Modify: `backend/pyproject.toml`

- [ ] **Step 1: Add dep**

In `[project] dependencies`, append a line so the list ends like:

```toml
    "litellm>=1.40.0",
    "python-multipart>=0.0.9",
    "google-cloud-storage>=2.18.0",
]
```

- [ ] **Step 2: Install**

Run: `cd backend && source venv/bin/activate && pip install -e .`
Expected: pip installs `google-cloud-storage` successfully.

- [ ] **Step 3: Commit**

```bash
git add backend/pyproject.toml
git commit -m "chore(deps): add google-cloud-storage for comment attachments"
```

---

## Task 3: Comments models — failing test

**Files:**
- Create: `backend/tests/domains/test_comments_models.py`

- [ ] **Step 1: Write the failing test**

```python
import pytest


@pytest.mark.asyncio
async def test_task_comment_columns_exist(db, sample_user):
    from app.domains.comments.models import TaskComment

    c = TaskComment(
        user_id=sample_user.id,
        task_id="dummy-task",
        body="hello",
        source="web",
    )
    db.add(c)
    await db.flush()
    assert c.id
    assert c.created_at
    assert c.updated_at
    assert c.source == "web"


@pytest.mark.asyncio
async def test_comment_attachment_columns_exist(db, sample_user):
    from app.domains.comments.models import CommentAttachment

    a = CommentAttachment(
        gcs_object="users/u1/comments/a1/x.jpg",
        mime_type="image/jpeg",
        uploaded=False,
    )
    db.add(a)
    await db.flush()
    assert a.id
    assert a.uploaded is False
```

- [ ] **Step 2: Run to verify failure**

Run: `cd backend && pytest tests/domains/test_comments_models.py -v`
Expected: FAIL — module `app.domains.comments.models` not found.

---

## Task 4: Comments models — implement

**Files:**
- Create: `backend/app/domains/comments/__init__.py`
- Create: `backend/app/domains/comments/models.py`

- [ ] **Step 1: Create empty package**

`backend/app/domains/comments/__init__.py` — empty file.

- [ ] **Step 2: Implement models**

`backend/app/domains/comments/models.py`:

```python
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class TaskComment(Base):
    __tablename__ = "task_comments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), nullable=False, index=True)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)  # web|telegram_reply|telegram_ai
    source_message_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ai_confidence: Mapped[float | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class CommentAttachment(Base):
    __tablename__ = "comment_attachments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    comment_id: Mapped[str | None] = mapped_column(
        ForeignKey("task_comments.id", ondelete="CASCADE"), nullable=True, index=True
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    gcs_object: Mapped[str] = mapped_column(String(512), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uploaded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
```

Note: `user_id` is duplicated on the attachment row so the sign-upload path can scope without a comment_id yet.

- [ ] **Step 3: Wire models into test conftest**

Modify `backend/tests/conftest.py` — add this import alongside the others:

```python
import app.domains.comments.models  # noqa: F401
```

- [ ] **Step 4: Run tests**

Run: `cd backend && pytest tests/domains/test_comments_models.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/comments/__init__.py backend/app/domains/comments/models.py backend/tests/domains/test_comments_models.py backend/tests/conftest.py
git commit -m "feat(comments): add TaskComment and CommentAttachment models"
```

---

## Task 5: Pending actions + outbound message models — failing test

**Files:**
- Create: `backend/tests/domains/test_telegram_models_new.py`

- [ ] **Step 1: Write the failing test**

```python
import pytest


@pytest.mark.asyncio
async def test_task_outbound_message_columns(db, sample_user):
    from app.domains.telegram.outbound_models import TaskOutboundMessage

    m = TaskOutboundMessage(
        user_id=sample_user.id,
        chat_id="123",
        message_id=42,
        task_id="task-x",
    )
    db.add(m)
    await db.flush()
    assert m.id
    assert m.created_at


@pytest.mark.asyncio
async def test_pending_telegram_action_columns(db, sample_user):
    from datetime import UTC, datetime, timedelta

    from app.domains.telegram.pending_actions_models import PendingTelegramAction

    p = PendingTelegramAction(
        user_id=sample_user.id,
        payload={"action": "complete", "candidate_task_ids": ["t1", "t2"]},
        staged_attachment_ids=[],
        chat_id="123",
        telegram_message_id=99,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    db.add(p)
    await db.flush()
    assert p.id
    assert p.payload["action"] == "complete"
```

- [ ] **Step 2: Run to verify failure**

Run: `cd backend && pytest tests/domains/test_telegram_models_new.py -v`
Expected: FAIL — modules not found.

---

## Task 6: Pending actions + outbound message models — implement

**Files:**
- Create: `backend/app/domains/telegram/outbound_models.py`
- Create: `backend/app/domains/telegram/pending_actions_models.py`
- Modify: `backend/tests/conftest.py`

- [ ] **Step 1: Implement outbound message model**

`backend/app/domains/telegram/outbound_models.py`:

```python
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class TaskOutboundMessage(Base):
    """Maps (chat_id, message_id) of a bot-sent task message to its task.

    A reply on this message is treated as an action against task_id.
    """

    __tablename__ = "task_outbound_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    chat_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    message_id: Mapped[int] = mapped_column(Integer, nullable=False)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
```

- [ ] **Step 2: Implement pending action model**

`backend/app/domains/telegram/pending_actions_models.py`:

```python
import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class PendingTelegramAction(Base):
    __tablename__ = "pending_telegram_actions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    staged_attachment_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    chat_id: Mapped[str] = mapped_column(String(64), nullable=False)
    telegram_message_id: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
```

- [ ] **Step 3: Register in test conftest**

In `backend/tests/conftest.py`, add alongside other model imports:

```python
import app.domains.telegram.outbound_models  # noqa: F401
import app.domains.telegram.pending_actions_models  # noqa: F401
```

- [ ] **Step 4: Run tests**

Run: `cd backend && pytest tests/domains/test_telegram_models_new.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/telegram/outbound_models.py backend/app/domains/telegram/pending_actions_models.py backend/tests/conftest.py backend/tests/domains/test_telegram_models_new.py
git commit -m "feat(telegram): add TaskOutboundMessage and PendingTelegramAction models"
```

---

## Task 7: Alembic migration

**Files:**
- Create: `backend/alembic/versions/<rev>_task_comments_and_actions.py`

- [ ] **Step 1: Generate migration**

Run: `cd backend && alembic revision --autogenerate -m "task comments and actions"`
Expected: a new file appears under `alembic/versions/` containing 4 `op.create_table` calls (`task_comments`, `comment_attachments`, `task_outbound_messages`, `pending_telegram_actions`).

- [ ] **Step 2: Review the generated migration**

Open the new file. Confirm:
- All 4 tables present.
- Foreign keys to `users.id` and `tasks.id` exist.
- `comment_attachments.comment_id` has `ondelete="CASCADE"`.
- No unrelated drops.

If the autogenerator missed any column constraint, add it inline.

- [ ] **Step 3: Apply migration**

Run: `cd backend && alembic upgrade head`
Expected: `INFO  [alembic.runtime.migration] Running upgrade ... -> ..., task comments and actions`. No errors.

- [ ] **Step 4: Verify schema**

Run: `cd backend && python -c "import sqlite3; c=sqlite3.connect('../data/jarvis.db'); print([r[0] for r in c.execute('SELECT name FROM sqlite_master WHERE type=\"table\"').fetchall()])"`
Expected: includes `task_comments`, `comment_attachments`, `task_outbound_messages`, `pending_telegram_actions`.

- [ ] **Step 5: Commit**

```bash
git add backend/alembic/versions/
git commit -m "feat(db): migrate task comments + telegram action tables"
```

---

## Task 8: Comments schemas

**Files:**
- Create: `backend/app/domains/comments/schemas.py`

- [ ] **Step 1: Implement**

```python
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
    task_id: str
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
```

- [ ] **Step 2: Quick smoke check**

Run: `cd backend && python -c "from app.domains.comments.schemas import CommentResponse; print(CommentResponse.model_fields.keys())"`
Expected: prints field names.

- [ ] **Step 3: Commit**

```bash
git add backend/app/domains/comments/schemas.py
git commit -m "feat(comments): add request/response schemas"
```

---

## Task 9: GCS storage wrapper — failing test

**Files:**
- Create: `backend/tests/domains/test_comments_storage.py`

- [ ] **Step 1: Write the failing test**

```python
import pytest


def test_storage_signs_upload_url(monkeypatch):
    from app.domains.comments import storage

    monkeypatch.setattr(storage, "_bucket_name", lambda: "test-bucket")

    fake = FakeBucket()
    monkeypatch.setattr(storage, "_get_bucket", lambda: fake)

    result = storage.sign_upload_url(
        gcs_object="users/u1/comments/a1/x.jpg", mime_type="image/jpeg", expires_seconds=600
    )
    assert result["url"].startswith("https://signed.example/")
    assert result["expires_at"]


def test_storage_signs_view_url(monkeypatch):
    from app.domains.comments import storage

    fake = FakeBucket()
    monkeypatch.setattr(storage, "_get_bucket", lambda: fake)

    result = storage.sign_view_url(gcs_object="users/u1/comments/a1/x.jpg", expires_seconds=600)
    assert result["url"].startswith("https://signed.example/")


class FakeBlob:
    def __init__(self, name): self.name = name; self.size = 1234; self.content_type = "image/jpeg"
    def generate_signed_url(self, **_): return f"https://signed.example/{self.name}"
    def reload(self): pass
    def exists(self): return True


class FakeBucket:
    def blob(self, name): return FakeBlob(name)
```

- [ ] **Step 2: Run to verify failure**

Run: `cd backend && pytest tests/domains/test_comments_storage.py -v`
Expected: FAIL — `app.domains.comments.storage` module not found.

---

## Task 10: GCS storage wrapper — implement

**Files:**
- Create: `backend/app/domains/comments/storage.py`

- [ ] **Step 1: Implement**

```python
"""GCS wrapper for comment image attachments.

All bytes flow directly between the browser/Telegram-bot worker and GCS via
short-lived signed URLs. The FastAPI process never holds image data.
"""

import logging
from datetime import UTC, datetime, timedelta

from google.cloud import storage as gcs

from app.config import settings

logger = logging.getLogger(__name__)

_client: gcs.Client | None = None


def _bucket_name() -> str:
    if not settings.gcs_comments_bucket:
        raise RuntimeError("GCS_COMMENTS_BUCKET is not configured")
    return settings.gcs_comments_bucket


def _get_bucket():
    global _client
    if _client is None:
        _client = gcs.Client()
    return _client.bucket(_bucket_name())


def sign_upload_url(*, gcs_object: str, mime_type: str, expires_seconds: int = 600) -> dict:
    blob = _get_bucket().blob(gcs_object)
    url = blob.generate_signed_url(
        version="v4",
        expiration=timedelta(seconds=expires_seconds),
        method="PUT",
        content_type=mime_type,
    )
    return {
        "url": url,
        "expires_at": datetime.now(UTC) + timedelta(seconds=expires_seconds),
    }


def sign_view_url(*, gcs_object: str, expires_seconds: int = 600) -> dict:
    blob = _get_bucket().blob(gcs_object)
    url = blob.generate_signed_url(
        version="v4",
        expiration=timedelta(seconds=expires_seconds),
        method="GET",
    )
    return {
        "url": url,
        "expires_at": datetime.now(UTC) + timedelta(seconds=expires_seconds),
    }


def stat_object(gcs_object: str) -> dict | None:
    blob = _get_bucket().blob(gcs_object)
    if not blob.exists():
        return None
    blob.reload()
    return {"size_bytes": blob.size, "mime_type": blob.content_type}


def delete_object(gcs_object: str) -> None:
    blob = _get_bucket().blob(gcs_object)
    if blob.exists():
        blob.delete()


def upload_bytes(*, gcs_object: str, data: bytes, mime_type: str) -> None:
    blob = _get_bucket().blob(gcs_object)
    blob.upload_from_string(data, content_type=mime_type)
```

- [ ] **Step 2: Run tests**

Run: `cd backend && pytest tests/domains/test_comments_storage.py -v`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add backend/app/domains/comments/storage.py backend/tests/domains/test_comments_storage.py
git commit -m "feat(comments): add GCS storage wrapper with signed URLs"
```

---

## Task 11: Fake-GCS test fixture

**Files:**
- Create: `backend/tests/conftest_storage.py`
- Modify: `backend/tests/conftest.py`

- [ ] **Step 1: Implement fake**

`backend/tests/conftest_storage.py`:

```python
"""In-memory fake of app.domains.comments.storage for tests.

Patched in via the `fake_gcs` fixture; never makes a real network call.
"""

from datetime import UTC, datetime, timedelta

import pytest

from app.domains.comments import storage


class _FakeStore:
    def __init__(self):
        self.objects: dict[str, dict] = {}
        self.signed_uploads: list[dict] = []
        self.signed_views: list[dict] = []
        self.deleted: list[str] = []

    def reset(self):
        self.objects.clear()
        self.signed_uploads.clear()
        self.signed_views.clear()
        self.deleted.clear()


@pytest.fixture
def fake_gcs(monkeypatch):
    store = _FakeStore()

    def sign_upload_url(*, gcs_object, mime_type, expires_seconds=600):
        store.signed_uploads.append({"gcs_object": gcs_object, "mime_type": mime_type})
        return {
            "url": f"https://fake.gcs/upload/{gcs_object}",
            "expires_at": datetime.now(UTC) + timedelta(seconds=expires_seconds),
        }

    def sign_view_url(*, gcs_object, expires_seconds=600):
        store.signed_views.append(gcs_object)
        return {
            "url": f"https://fake.gcs/view/{gcs_object}",
            "expires_at": datetime.now(UTC) + timedelta(seconds=expires_seconds),
        }

    def stat_object(gcs_object):
        return store.objects.get(gcs_object)

    def delete_object(gcs_object):
        store.deleted.append(gcs_object)
        store.objects.pop(gcs_object, None)

    def upload_bytes(*, gcs_object, data, mime_type):
        store.objects[gcs_object] = {"size_bytes": len(data), "mime_type": mime_type}

    monkeypatch.setattr(storage, "sign_upload_url", sign_upload_url)
    monkeypatch.setattr(storage, "sign_view_url", sign_view_url)
    monkeypatch.setattr(storage, "stat_object", stat_object)
    monkeypatch.setattr(storage, "delete_object", delete_object)
    monkeypatch.setattr(storage, "upload_bytes", upload_bytes)

    return store
```

- [ ] **Step 2: Re-export fixture from main conftest**

In `backend/tests/conftest.py`, add at the bottom:

```python
from tests.conftest_storage import fake_gcs  # noqa: E402,F401
```

- [ ] **Step 3: Smoke check**

Run: `cd backend && pytest tests/domains/test_comments_storage.py -v`
Expected: still PASS — unrelated, just confirms imports didn't break.

- [ ] **Step 4: Commit**

```bash
git add backend/tests/conftest_storage.py backend/tests/conftest.py
git commit -m "test(comments): add in-memory fake GCS fixture"
```

---

## Task 12: Comments service — failing tests

**Files:**
- Create: `backend/tests/domains/test_comments_service.py`

- [ ] **Step 1: Write failing tests**

```python
import pytest


@pytest.fixture
async def sample_task(db, sample_user):
    from app.domains.tasks.models import Task

    t = Task(user_id=sample_user.id, title="Pick up dry cleaning")
    db.add(t)
    await db.flush()
    return t


@pytest.mark.asyncio
async def test_create_comment_text_only(db, sample_user, sample_task):
    from app.domains.comments.service import create_comment

    c = await create_comment(
        db, sample_user.id, sample_task.id,
        body="hello", source="web", attachment_ids=[],
    )
    assert c.body == "hello"
    assert c.source == "web"
    assert c.task_id == sample_task.id


@pytest.mark.asyncio
async def test_create_comment_image_only(db, sample_user, sample_task, fake_gcs):
    from app.domains.comments.service import create_comment, register_attachment_for_upload

    a = await register_attachment_for_upload(
        db, sample_user.id, filename="x.jpg", mime_type="image/jpeg", size_bytes=100,
    )
    c = await create_comment(
        db, sample_user.id, sample_task.id,
        body=None, source="web", attachment_ids=[a.id],
    )
    assert c.body is None
    await db.refresh(a)
    assert a.comment_id == c.id


@pytest.mark.asyncio
async def test_list_comments_chronological(db, sample_user, sample_task):
    from app.domains.comments.service import create_comment, list_comments_for_task

    a = await create_comment(db, sample_user.id, sample_task.id, body="first", source="web", attachment_ids=[])
    b = await create_comment(db, sample_user.id, sample_task.id, body="second", source="web", attachment_ids=[])
    rows = await list_comments_for_task(db, sample_user.id, sample_task.id)
    assert [c.id for c in rows] == [a.id, b.id]


@pytest.mark.asyncio
async def test_cross_user_returns_404(db, sample_user, sample_task):
    from app.core.models import User
    from app.domains.comments.service import list_comments_for_task

    other = User(email="o@e.com", password_hash="x", name="O")
    db.add(other)
    await db.flush()

    with pytest.raises(LookupError):
        await list_comments_for_task(db, other.id, sample_task.id)


@pytest.mark.asyncio
async def test_delete_comment_cascades_and_queues_gcs_deletes(db, sample_user, sample_task, fake_gcs):
    from app.domains.comments.service import (
        create_comment, delete_comment, register_attachment_for_upload,
    )

    a = await register_attachment_for_upload(
        db, sample_user.id, filename="x.jpg", mime_type="image/jpeg", size_bytes=100,
    )
    c = await create_comment(
        db, sample_user.id, sample_task.id,
        body=None, source="web", attachment_ids=[a.id],
    )
    gcs_obj = a.gcs_object
    await delete_comment(db, sample_user.id, c.id)
    assert gcs_obj in fake_gcs.deleted
```

- [ ] **Step 2: Run to verify failure**

Run: `cd backend && pytest tests/domains/test_comments_service.py -v`
Expected: FAIL — `app.domains.comments.service` not found.

---

## Task 13: Comments service — implement

**Files:**
- Create: `backend/app/domains/comments/service.py`

- [ ] **Step 1: Implement**

```python
import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.domains.comments import storage
from app.domains.comments.models import CommentAttachment, TaskComment
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


async def _ensure_task_owned(db: AsyncSession, user_id: str, task_id: str) -> Task:
    result = await db.execute(
        select(Task).where(Task.id == task_id, Task.user_id == user_id)
    )
    task = result.scalar_one_or_none()
    if task is None:
        raise LookupError(f"Task not found: {task_id}")
    return task


async def list_comments_for_task(
    db: AsyncSession, user_id: str, task_id: str
) -> list[TaskComment]:
    await _ensure_task_owned(db, user_id, task_id)
    result = await db.execute(
        select(TaskComment)
        .options(selectinload(TaskComment.attachments) if hasattr(TaskComment, "attachments") else selectinload(TaskComment.id))
        .where(TaskComment.task_id == task_id, TaskComment.user_id == user_id)
        .order_by(TaskComment.created_at.asc())
    )
    return list(result.scalars().all())


async def create_comment(
    db: AsyncSession,
    user_id: str,
    task_id: str,
    *,
    body: str | None,
    source: str,
    attachment_ids: list[str],
    source_message_id: str | None = None,
    ai_confidence: float | None = None,
) -> TaskComment:
    if not body and not attachment_ids:
        raise ValueError("Comment must have body or attachments")

    await _ensure_task_owned(db, user_id, task_id)

    c = TaskComment(
        user_id=user_id,
        task_id=task_id,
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
            )
        )
        rows = list(result.scalars().all())
        if len(rows) != len(attachment_ids):
            raise LookupError("One or more attachments not found or already attached")
        for a in rows:
            a.comment_id = c.id
        await db.flush()

    await db.refresh(c)
    logger.info("Comment created id=%s task=%s user=%s source=%s", c.id, task_id, user_id, source)
    return c


async def update_comment(
    db: AsyncSession, user_id: str, comment_id: str, body: str
) -> TaskComment:
    result = await db.execute(
        select(TaskComment).where(TaskComment.id == comment_id, TaskComment.user_id == user_id)
    )
    c = result.scalar_one_or_none()
    if c is None:
        raise LookupError(f"Comment not found: {comment_id}")
    c.body = body
    await db.flush()
    await db.refresh(c)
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
    return a


async def finalize_attachment(
    db: AsyncSession, user_id: str, attachment_id: str
) -> CommentAttachment:
    result = await db.execute(
        select(CommentAttachment).where(
            CommentAttachment.id == attachment_id, CommentAttachment.user_id == user_id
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
    return a


async def create_telegram_attachment(
    db: AsyncSession,
    user_id: str,
    *,
    gcs_object: str,
    mime_type: str,
    size_bytes: int,
) -> CommentAttachment:
    """Used by the Telegram photo ingestor — bot has already streamed bytes to GCS."""
    a = CommentAttachment(
        user_id=user_id,
        comment_id=None,
        gcs_object=gcs_object,
        mime_type=mime_type,
        size_bytes=size_bytes,
        uploaded=True,
    )
    db.add(a)
    await db.flush()
    return a


def attachment_view_url(attachment: CommentAttachment, *, expires_seconds: int = 600) -> dict:
    return storage.sign_view_url(gcs_object=attachment.gcs_object, expires_seconds=expires_seconds)
```

- [ ] **Step 2: Add the relationship**

Modify `backend/app/domains/comments/models.py` — add a `relationship` import + relationship on `TaskComment`:

```python
from sqlalchemy.orm import Mapped, mapped_column, relationship
```

Inside `TaskComment`, after the columns:

```python
    attachments: Mapped[list["CommentAttachment"]] = relationship(
        "CommentAttachment", lazy="selectin", cascade="all, delete-orphan",
        primaryjoin="TaskComment.id == CommentAttachment.comment_id",
    )
```

Now simplify the `list_comments_for_task` query — drop the conditional `selectinload` and rely on `lazy="selectin"`:

```python
async def list_comments_for_task(
    db: AsyncSession, user_id: str, task_id: str
) -> list[TaskComment]:
    await _ensure_task_owned(db, user_id, task_id)
    result = await db.execute(
        select(TaskComment)
        .where(TaskComment.task_id == task_id, TaskComment.user_id == user_id)
        .order_by(TaskComment.created_at.asc())
    )
    return list(result.scalars().all())
```

- [ ] **Step 3: Run tests**

Run: `cd backend && pytest tests/domains/test_comments_service.py -v`
Expected: all PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/app/domains/comments/service.py backend/app/domains/comments/models.py backend/tests/domains/test_comments_service.py
git commit -m "feat(comments): service for create/list/update/delete + attachment sign+finalize"
```

---

## Task 14: Comments router — failing tests

**Files:**
- Create: `backend/tests/domains/test_comments_router.py`

- [ ] **Step 1: Write failing tests**

```python
import pytest


async def _login(client, db):
    """Helper: return Authorization header for sample_user using existing /api/auth/login."""
    from app.core.auth.security import hash_password
    from app.core.models import User

    pw_hash = hash_password("pass123")
    u = User(email="rt@e.com", password_hash=pw_hash, name="RT")
    db.add(u)
    await db.flush()
    r = await client.post("/api/auth/login", json={"email": "rt@e.com", "password": "pass123"})  # pragma: allowlist secret
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, u


@pytest.mark.asyncio
async def test_create_and_list_comment(client, db, fake_gcs):
    headers, user = await _login(client, db)
    from app.domains.tasks.models import Task

    t = Task(user_id=user.id, title="t1")
    db.add(t)
    await db.flush()

    r = await client.post(
        f"/api/tasks/{t.id}/comments",
        headers=headers,
        json={"body": "hello", "attachment_ids": []},
    )
    assert r.status_code == 200, r.text
    cid = r.json()["id"]

    r2 = await client.get(f"/api/tasks/{t.id}/comments", headers=headers)
    assert r2.status_code == 200
    assert [c["id"] for c in r2.json()] == [cid]


@pytest.mark.asyncio
async def test_sign_upload_returns_signed_url(client, db, fake_gcs):
    headers, user = await _login(client, db)
    r = await client.post(
        "/api/comments/attachments/sign-upload",
        headers=headers,
        json={"filename": "x.jpg", "mime_type": "image/jpeg", "size_bytes": 100},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["upload_url"].startswith("https://fake.gcs/upload/")
    assert body["attachment_id"]
    assert body["gcs_object"]
```

- [ ] **Step 2: Run to verify failure**

Run: `cd backend && pytest tests/domains/test_comments_router.py -v`
Expected: FAIL — 404 on the routes (router not registered yet).

---

## Task 15: Comments router — implement

**Files:**
- Create: `backend/app/domains/comments/router.py`
- Modify: `backend/app/main.py`

- [ ] **Step 1: Implement router**

```python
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
    except LookupError:
        raise HTTPException(status_code=404, detail="Task not found")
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
            db, current_user.id, task_id,
            body=payload.body, source="web", attachment_ids=payload.attachment_ids,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="Task or attachment not found")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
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
    except LookupError:
        raise HTTPException(status_code=404, detail="Comment not found")
    return _to_response(c)


@router.delete("/comments/{comment_id}")
async def delete_comment(
    comment_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        await service.delete_comment(db, current_user.id, comment_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Comment not found")
    return {"ok": True}


@router.post("/comments/attachments/sign-upload", response_model=SignUploadResponse)
async def sign_upload(
    payload: SignUploadRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        a = await service.register_attachment_for_upload(
            db, current_user.id,
            filename=payload.filename, mime_type=payload.mime_type, size_bytes=payload.size_bytes,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    signed = storage.sign_upload_url(gcs_object=a.gcs_object, mime_type=a.mime_type)
    return SignUploadResponse(
        attachment_id=a.id, upload_url=signed["url"],
        gcs_object=a.gcs_object, expires_at=signed["expires_at"],
    )


@router.post("/comments/attachments/{attachment_id}/finalize")
async def finalize_attachment(
    attachment_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        a = await service.finalize_attachment(db, current_user.id, attachment_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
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
            CommentAttachment.id == attachment_id, CommentAttachment.user_id == current_user.id
        )
    )
    a = result.scalar_one_or_none()
    if a is None:
        raise HTTPException(status_code=404, detail="Attachment not found")
    signed = storage.sign_view_url(gcs_object=a.gcs_object)
    return ViewUrlResponse(url=signed["url"], expires_at=signed["expires_at"])
```

- [ ] **Step 2: Register router**

In `backend/app/main.py`, add the import alongside the others:

```python
from app.domains.comments.router import router as comments_router
```

And register it after `tasks_router`:

```python
app.include_router(comments_router)
```

- [ ] **Step 3: Run router tests**

Run: `cd backend && pytest tests/domains/test_comments_router.py -v`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/app/domains/comments/router.py backend/app/main.py backend/tests/domains/test_comments_router.py
git commit -m "feat(comments): REST router for comments + attachments"
```

---

## Task 16: comment_count on TaskResponse

**Files:**
- Modify: `backend/app/domains/tasks/schemas.py`
- Modify: `backend/app/domains/tasks/service.py`
- Modify: `backend/app/domains/tasks/router.py`
- Create: `backend/tests/domains/test_task_comment_count.py`

- [ ] **Step 1: Failing test**

`backend/tests/domains/test_task_comment_count.py`:

```python
import pytest


@pytest.mark.asyncio
async def test_task_response_includes_comment_count(client, db, fake_gcs):
    from app.core.auth.security import hash_password
    from app.core.models import User
    from app.domains.tasks.models import Task

    u = User(email="cc@e.com", password_hash=hash_password("p"), name="CC")
    db.add(u); await db.flush()
    t = Task(user_id=u.id, title="t1")
    db.add(t); await db.flush()

    r = await client.post("/api/auth/login", json={"email": "cc@e.com", "password": "p"})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    r0 = await client.get("/api/tasks", headers=headers)
    assert r0.status_code == 200
    assert r0.json()[0]["comment_count"] == 0

    await client.post(
        f"/api/tasks/{t.id}/comments", headers=headers,
        json={"body": "hi", "attachment_ids": []},
    )
    r1 = await client.get("/api/tasks", headers=headers)
    assert r1.json()[0]["comment_count"] == 1
```

Run: `cd backend && pytest tests/domains/test_task_comment_count.py -v`
Expected: FAIL — `comment_count` not on response.

- [ ] **Step 2: Add to schema**

In `backend/app/domains/tasks/schemas.py` — add to `TaskResponse`:

```python
    comment_count: int = 0
```

- [ ] **Step 3: Populate in service**

Modify `list_tasks` in `backend/app/domains/tasks/service.py` to LEFT JOIN COUNT. Replace the existing function with:

```python
async def list_tasks(
    db: AsyncSession, user_id: str, status: str | None = None, priority: int | None = None
) -> list[Task]:
    from sqlalchemy import func as sa_func

    from app.domains.comments.models import TaskComment

    subq = (
        select(TaskComment.task_id, sa_func.count(TaskComment.id).label("cnt"))
        .group_by(TaskComment.task_id)
        .subquery()
    )
    query = select(Task, sa_func.coalesce(subq.c.cnt, 0).label("comment_count")).outerjoin(
        subq, subq.c.task_id == Task.id
    ).where(Task.user_id == user_id)
    if status is not None:
        query = query.where(Task.status == status)
    if priority is not None:
        query = query.where(Task.priority == priority)
    result = await db.execute(query)
    rows = result.all()
    tasks: list[Task] = []
    for task, cnt in rows:
        task.comment_count = int(cnt)  # attach as a transient attr
        tasks.append(task)
    logger.debug("Listed tasks user=%s status=%s count=%d", user_id, status, len(tasks))
    return tasks
```

Also patch `get_task` to populate the same field:

```python
async def get_task(db: AsyncSession, user_id: str, task_id: str) -> Task | None:
    result = await db.execute(select(Task).where(Task.id == task_id, Task.user_id == user_id))
    task = result.scalar_one_or_none()
    if task is None:
        return None
    from sqlalchemy import func as sa_func

    from app.domains.comments.models import TaskComment

    cnt_result = await db.execute(
        select(sa_func.count(TaskComment.id)).where(TaskComment.task_id == task.id)
    )
    task.comment_count = int(cnt_result.scalar_one())
    return task
```

- [ ] **Step 4: Update other list_*  functions**

Apply the same join pattern to `list_tasks_for_week`, `list_backlog`, `list_board_tasks`. To avoid duplicating the join logic, extract a helper `_with_comment_counts(query)` at the top of `service.py`:

```python
def _with_comment_counts(query):
    from sqlalchemy import func as sa_func

    from app.domains.comments.models import TaskComment

    subq = (
        select(TaskComment.task_id, sa_func.count(TaskComment.id).label("cnt"))
        .group_by(TaskComment.task_id)
        .subquery()
    )
    return query.add_columns(sa_func.coalesce(subq.c.cnt, 0).label("comment_count")).outerjoin(
        subq, subq.c.task_id == Task.id
    )


def _hydrate_rows(rows) -> list[Task]:
    out: list[Task] = []
    for task, cnt in rows:
        task.comment_count = int(cnt)
        out.append(task)
    return out
```

Then refactor `list_tasks` and the others to call these helpers. Each function builds its `query = select(Task)...` then wraps with `_with_comment_counts(query)` and returns `_hydrate_rows(result.all())`.

- [ ] **Step 5: Add `comment_count` as a model attribute**

In `backend/app/domains/tasks/models.py`, after the column definitions, add:

```python
    # Populated dynamically by service.py for response serialization. Not a column.
    comment_count: int = 0  # type: ignore[assignment]
```

This stops Pydantic's `from_attributes` from raising `AttributeError` when the join didn't run (e.g., direct construction in tests).

- [ ] **Step 6: Run tests**

Run: `cd backend && pytest tests/domains/test_task_comment_count.py tests/domains/test_tasks.py -v`
Expected: all PASS (existing task tests should still work; if any break, fix the join helper, don't disable tests).

- [ ] **Step 7: Commit**

```bash
git add backend/app/domains/tasks/schemas.py backend/app/domains/tasks/service.py backend/app/domains/tasks/models.py backend/tests/domains/test_task_comment_count.py
git commit -m "feat(tasks): expose comment_count on TaskResponse via LEFT JOIN"
```

---

# Phase 2 — Generic task action dispatcher

## Task 17: TaskAction schema in AI layer

**Files:**
- Modify: `backend/app/ai/schemas.py`
- Create: `backend/tests/ai/test_task_action_schema.py`

- [ ] **Step 1: Failing test**

```python
def test_task_action_schema_round_trips():
    from app.ai.schemas import TaskAction

    a = TaskAction(
        action="complete",
        target_task_id="t1",
        target_confidence=0.9,
        candidate_task_ids=["t1"],
    )
    assert a.action == "complete"
    assert a.target_confidence == 0.9


def test_task_action_comment_with_attachments():
    from app.ai.schemas import TaskAction

    a = TaskAction(
        action="comment",
        target_task_id=None,
        target_confidence=0.4,
        candidate_task_ids=["t1", "t2"],
        body="budget is 10k",
        attachment_telegram_file_ids=["AAAA"],
    )
    assert a.body == "budget is 10k"
    assert a.attachment_telegram_file_ids == ["AAAA"]
```

Run: `cd backend && pytest tests/ai/test_task_action_schema.py -v`
Expected: FAIL — `TaskAction` not exported.

- [ ] **Step 2: Implement schema**

In `backend/app/ai/schemas.py`, add:

```python
from datetime import date, time
from typing import Literal


class TaskAction(BaseModel):
    action: Literal["comment", "complete", "skip", "defer", "schedule"]
    target_task_id: str | None = None
    target_confidence: float = 0.0
    candidate_task_ids: list[str] = []
    body: str | None = None
    attachment_telegram_file_ids: list[str] = []
    skip_reason: str | None = None
    defer_until: date | None = None
    defer_reason: str | None = None
    schedule_date: date | None = None
    schedule_time: time | None = None
```

- [ ] **Step 3: Run tests**

Run: `cd backend && pytest tests/ai/test_task_action_schema.py -v`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/app/ai/schemas.py backend/tests/ai/test_task_action_schema.py
git commit -m "feat(ai): add TaskAction extraction schema"
```

---

## Task 18: Action dispatcher — failing tests

**Files:**
- Create: `backend/tests/domains/test_task_actions.py`

- [ ] **Step 1: Failing tests**

```python
import pytest


@pytest.fixture
async def sample_task(db, sample_user):
    from app.domains.tasks.models import Task

    t = Task(user_id=sample_user.id, title="Pick up dry cleaning", status="confirmed")
    db.add(t); await db.flush()
    return t


@pytest.mark.asyncio
async def test_apply_complete_action(db, sample_user, sample_task):
    from app.domains.tasks.actions import apply_task_action

    result = await apply_task_action(
        db, sample_user.id,
        action="complete", target_task_id=sample_task.id,
        confidence=1.0, auto_applied=True, payload={},
    )
    assert result["action"] == "complete"
    await db.refresh(sample_task)
    assert sample_task.status == "done"


@pytest.mark.asyncio
async def test_apply_skip_action_with_reason(db, sample_user, sample_task):
    from app.domains.tasks.actions import apply_task_action

    await apply_task_action(
        db, sample_user.id,
        action="skip", target_task_id=sample_task.id,
        confidence=0.9, auto_applied=True,
        payload={"skip_reason": "too busy"},
    )
    await db.refresh(sample_task)
    assert sample_task.status == "skipped"


@pytest.mark.asyncio
async def test_apply_defer_action(db, sample_user, sample_task):
    from datetime import date, timedelta
    from app.domains.tasks.actions import apply_task_action

    target = date.today() + timedelta(days=3)
    await apply_task_action(
        db, sample_user.id,
        action="defer", target_task_id=sample_task.id,
        confidence=0.9, auto_applied=True,
        payload={"defer_until": target.isoformat(), "defer_reason": "rain"},
    )
    await db.refresh(sample_task)
    assert sample_task.scheduled_date == target


@pytest.mark.asyncio
async def test_apply_schedule_action(db, sample_user, sample_task):
    from datetime import date, time, timedelta
    from app.domains.tasks.actions import apply_task_action

    target = date.today() + timedelta(days=1)
    await apply_task_action(
        db, sample_user.id,
        action="schedule", target_task_id=sample_task.id,
        confidence=0.9, auto_applied=True,
        payload={"schedule_date": target.isoformat(), "schedule_time": "09:00:00"},
    )
    await db.refresh(sample_task)
    assert sample_task.scheduled_date == target
    assert sample_task.scheduled_time == time(9, 0)


@pytest.mark.asyncio
async def test_apply_comment_action(db, sample_user, sample_task, fake_gcs):
    from app.domains.tasks.actions import apply_task_action

    await apply_task_action(
        db, sample_user.id,
        action="comment", target_task_id=sample_task.id,
        confidence=0.9, auto_applied=True,
        payload={"body": "budget is 10k", "source": "telegram_ai", "attachment_ids": []},
    )
    from sqlalchemy import select
    from app.domains.comments.models import TaskComment

    rows = (await db.execute(select(TaskComment).where(TaskComment.task_id == sample_task.id))).scalars().all()
    assert len(list(rows)) == 1


@pytest.mark.asyncio
async def test_unknown_action_raises(db, sample_user, sample_task):
    from app.domains.tasks.actions import apply_task_action

    with pytest.raises(ValueError):
        await apply_task_action(
            db, sample_user.id,
            action="bogus", target_task_id=sample_task.id,
            confidence=0.9, auto_applied=True, payload={},
        )


@pytest.mark.asyncio
async def test_audit_log_written(db, sample_user, sample_task):
    from sqlalchemy import select
    from app.domains.audit.models import AIAuditLog
    from app.domains.tasks.actions import apply_task_action

    await apply_task_action(
        db, sample_user.id,
        action="complete", target_task_id=sample_task.id,
        confidence=0.9, auto_applied=True, payload={},
    )
    rows = (await db.execute(select(AIAuditLog).where(AIAuditLog.user_id == sample_user.id))).scalars().all()
    assert len(rows) >= 1
    last = rows[-1]
    assert "complete" in (last.action or "")
```

Run: `cd backend && pytest tests/domains/test_task_actions.py -v`
Expected: FAIL — `apply_task_action` not found.

---

## Task 19: Action dispatcher — implement

**Files:**
- Create: `backend/app/domains/tasks/actions.py`

- [ ] **Step 1: Inspect existing audit model**

Run: `grep -n "class AIAuditLog\|class AuditLog" backend/app/domains/audit/models.py | head -10`

Read `backend/app/domains/audit/models.py` and `backend/app/domains/audit/service.py` to find the existing audit-write helper. Use whatever helper exists; if there is no helper, instantiate the model directly.

- [ ] **Step 2: Implement dispatcher**

```python
"""Generic task-action dispatcher.

Routes a `task_action` payload (from Telegram inbound or any future caller) to
the existing tasks service functions, then writes an ai_audit_logs row. Adding
a new action == one new key in ACTION_HANDLERS.
"""

import logging
from datetime import date, datetime, time

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audit.models import AIAuditLog
from app.domains.comments.service import create_comment
from app.domains.tasks.service import (
    complete_task,
    defer_task,
    get_task,
    schedule_task,
    skip_task,
)

logger = logging.getLogger(__name__)


async def _load_task(db, user_id, task_id):
    task = await get_task(db, user_id, task_id)
    if task is None:
        raise LookupError(f"Task not found: {task_id}")
    return task


async def _handle_complete(db, user_id, task_id, payload):
    task = await _load_task(db, user_id, task_id)
    await complete_task(db, task)
    return {"task_id": task.id, "title": task.title}


async def _handle_skip(db, user_id, task_id, payload):
    task = await _load_task(db, user_id, task_id)
    await skip_task(db, task, reason=payload.get("skip_reason"))
    return {"task_id": task.id, "title": task.title, "reason": payload.get("skip_reason")}


async def _handle_defer(db, user_id, task_id, payload):
    task = await _load_task(db, user_id, task_id)
    until = payload.get("defer_until")
    if isinstance(until, str):
        until = date.fromisoformat(until)
    await defer_task(db, task, new_date=until, reason=payload.get("defer_reason"))
    return {"task_id": task.id, "title": task.title, "defer_until": until.isoformat() if until else None}


async def _handle_schedule(db, user_id, task_id, payload):
    task = await _load_task(db, user_id, task_id)
    sd = payload.get("schedule_date")
    st = payload.get("schedule_time")
    if isinstance(sd, str):
        sd = date.fromisoformat(sd)
    if isinstance(st, str):
        st = time.fromisoformat(st)
    await schedule_task(db, task, scheduled_date=sd, scheduled_time=st)
    return {
        "task_id": task.id, "title": task.title,
        "schedule_date": sd.isoformat() if sd else None,
        "schedule_time": st.isoformat() if st else None,
    }


async def _handle_comment(db, user_id, task_id, payload):
    c = await create_comment(
        db, user_id, task_id,
        body=payload.get("body"),
        source=payload.get("source", "telegram_ai"),
        attachment_ids=payload.get("attachment_ids", []) or [],
        source_message_id=payload.get("source_message_id"),
        ai_confidence=payload.get("ai_confidence"),
    )
    return {"task_id": task_id, "comment_id": c.id}


ACTION_HANDLERS = {
    "complete": _handle_complete,
    "skip": _handle_skip,
    "defer": _handle_defer,
    "schedule": _handle_schedule,
    "comment": _handle_comment,
}


async def apply_task_action(
    db: AsyncSession,
    user_id: str,
    *,
    action: str,
    target_task_id: str,
    confidence: float,
    auto_applied: bool,
    payload: dict,
) -> dict:
    handler = ACTION_HANDLERS.get(action)
    if handler is None:
        raise ValueError(f"Unknown task action: {action}")
    if not target_task_id:
        raise ValueError("target_task_id required")

    detail = await handler(db, user_id, target_task_id, payload)

    audit = AIAuditLog(
        user_id=user_id,
        action=f"task_action:{action}",
        # Use whichever fields the existing AIAuditLog has — adapt during implementation.
        # Safe minimum: store target + confidence + auto_applied in `metadata` JSON if present.
        metadata={
            "target_task_id": target_task_id,
            "confidence": confidence,
            "auto_applied": auto_applied,
            "detail": detail,
        } if hasattr(AIAuditLog, "metadata") else None,
    )
    db.add(audit)
    await db.flush()

    logger.info(
        "task_action applied user=%s action=%s task=%s conf=%.2f auto=%s",
        user_id, action, target_task_id, confidence, auto_applied,
    )
    return {"action": action, **detail}
```

**Adaptation note for the engineer:** the AIAuditLog model's exact field names may differ. Open `app/domains/audit/models.py` and use whatever columns exist. If there's no `metadata` JSON column, store the same dict via `description=str({...})` or whatever text column the model has. Don't change the audit model — adapt this caller.

- [ ] **Step 3: Run tests**

Run: `cd backend && pytest tests/domains/test_task_actions.py -v`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/app/domains/tasks/actions.py backend/tests/domains/test_task_actions.py
git commit -m "feat(tasks): generic action dispatcher (complete/skip/defer/schedule/comment)"
```

---

# Phase 3 — Telegram capture (reply path + photo ingest)

## Task 20: Extend TelegramMessage schema for photos & replies

**Files:**
- Modify: `backend/app/domains/telegram/schemas.py`
- Create: `backend/tests/domains/test_telegram_schemas.py`

- [ ] **Step 1: Failing test**

```python
def test_message_parses_photo_and_reply():
    from app.domains.telegram.schemas import TelegramUpdate

    update = TelegramUpdate.model_validate({
        "update_id": 1,
        "message": {
            "message_id": 42,
            "date": 0,
            "chat": {"id": 123, "type": "private"},
            "photo": [
                {"file_id": "small", "file_unique_id": "u1", "width": 90, "height": 90, "file_size": 1000},
                {"file_id": "large", "file_unique_id": "u2", "width": 1280, "height": 720, "file_size": 50000},
            ],
            "caption": "receipt",
            "reply_to_message": {
                "message_id": 99,
                "date": 0,
                "chat": {"id": 123, "type": "private"},
            },
        },
    })
    msg = update.message
    assert msg.photo and msg.photo[-1].file_id == "large"
    assert msg.caption == "receipt"
    assert msg.reply_to_message and msg.reply_to_message.message_id == 99
```

Run: `cd backend && pytest tests/domains/test_telegram_schemas.py -v`
Expected: FAIL — fields don't exist.

- [ ] **Step 2: Extend schemas**

```python
class TelegramPhotoSize(BaseModel):
    file_id: str
    file_unique_id: str
    width: int
    height: int
    file_size: int | None = None


class TelegramMessage(BaseModel):
    message_id: int
    chat: TelegramChat
    from_user: TelegramUser | None = Field(default=None, alias="from")
    text: str | None = None
    caption: str | None = None
    photo: list[TelegramPhotoSize] | None = None
    reply_to_message: "TelegramMessage | None" = None
    date: int

    model_config = {"populate_by_name": True}


TelegramMessage.model_rebuild()
```

- [ ] **Step 3: Run tests**

Run: `cd backend && pytest tests/domains/test_telegram_schemas.py -v`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/app/domains/telegram/schemas.py backend/tests/domains/test_telegram_schemas.py
git commit -m "feat(telegram): parse photo, caption, reply_to_message"
```

---

## Task 21: Telegram client `get_file` + `send_message` returns full message

**Files:**
- Modify: `backend/app/domains/telegram/client.py`

- [ ] **Step 1: Add `get_file`**

Add this method to `TelegramClient` (after `delete_message`):

```python
    async def get_file(self, file_id: str) -> dict | None:
        return await self._post("getFile", {"file_id": file_id})

    async def download_file(self, file_path: str) -> bytes:
        url = f"https://api.telegram.org/file/bot{self._token}/{file_path}"
        resp = await self._http.get(url)
        resp.raise_for_status()
        return resp.content
```

- [ ] **Step 2: Verify `send_message` returns the full result**

The existing implementation already returns `body.get("result")` from `_post`, which is the full message dict including `message_id`. No change needed — confirm by reading `_post`.

- [ ] **Step 3: Commit**

```bash
git add backend/app/domains/telegram/client.py
git commit -m "feat(telegram): add get_file/download_file for photo ingest"
```

---

## Task 22: TaskOutboundMessage service — failing tests

**Files:**
- Create: `backend/tests/domains/test_telegram_outbound_messages.py`

- [ ] **Step 1: Failing tests**

```python
import pytest


@pytest.mark.asyncio
async def test_record_and_lookup_outbound(db, sample_user):
    from app.domains.tasks.models import Task
    from app.domains.telegram import outbound_messages

    t = Task(user_id=sample_user.id, title="x")
    db.add(t); await db.flush()

    await outbound_messages.record(
        db, user_id=sample_user.id, chat_id="123", message_id=42, task_id=t.id,
    )
    found = await outbound_messages.lookup(db, chat_id="123", message_id=42)
    assert found is not None
    assert found.task_id == t.id
    assert found.user_id == sample_user.id


@pytest.mark.asyncio
async def test_lookup_miss_returns_none(db):
    from app.domains.telegram import outbound_messages

    found = await outbound_messages.lookup(db, chat_id="x", message_id=999)
    assert found is None
```

Run: `cd backend && pytest tests/domains/test_telegram_outbound_messages.py -v`
Expected: FAIL.

---

## Task 23: TaskOutboundMessage service — implement

**Files:**
- Create: `backend/app/domains/telegram/outbound_messages.py`

- [ ] **Step 1: Implement**

```python
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.telegram.outbound_models import TaskOutboundMessage

logger = logging.getLogger(__name__)


async def record(
    db: AsyncSession, *, user_id: str, chat_id: str, message_id: int, task_id: str
) -> TaskOutboundMessage:
    row = TaskOutboundMessage(
        user_id=user_id, chat_id=chat_id, message_id=message_id, task_id=task_id
    )
    db.add(row)
    await db.flush()
    logger.debug("Recorded task outbound chat=%s msg=%d task=%s", chat_id, message_id, task_id)
    return row


async def lookup(
    db: AsyncSession, *, chat_id: str, message_id: int
) -> TaskOutboundMessage | None:
    result = await db.execute(
        select(TaskOutboundMessage).where(
            TaskOutboundMessage.chat_id == chat_id,
            TaskOutboundMessage.message_id == message_id,
        )
    )
    return result.scalar_one_or_none()
```

- [ ] **Step 2: Run tests**

Run: `cd backend && pytest tests/domains/test_telegram_outbound_messages.py -v`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add backend/app/domains/telegram/outbound_messages.py backend/tests/domains/test_telegram_outbound_messages.py
git commit -m "feat(telegram): outbound-message ↔ task lookup table"
```

---

## Task 24: PendingTelegramAction service — failing tests

**Files:**
- Create: `backend/tests/domains/test_telegram_pending_actions.py`

- [ ] **Step 1: Failing tests**

```python
import pytest


@pytest.mark.asyncio
async def test_create_and_load_pending(db, sample_user):
    from app.domains.telegram import pending_actions

    p = await pending_actions.create(
        db, user_id=sample_user.id,
        payload={"action": "complete", "candidate_task_ids": ["t1", "t2"]},
        staged_attachment_ids=[],
        chat_id="123", telegram_message_id=99,
        ttl_seconds=3600,
    )
    loaded = await pending_actions.get(db, p.id)
    assert loaded.id == p.id
    assert loaded.payload["action"] == "complete"


@pytest.mark.asyncio
async def test_expired_returns_none(db, sample_user):
    from datetime import UTC, datetime, timedelta
    from app.domains.telegram import pending_actions

    p = await pending_actions.create(
        db, user_id=sample_user.id,
        payload={"action": "complete"},
        staged_attachment_ids=[],
        chat_id="123", telegram_message_id=99, ttl_seconds=3600,
    )
    p.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db.flush()
    loaded = await pending_actions.get_active(db, p.id)
    assert loaded is None


@pytest.mark.asyncio
async def test_delete_clears_row(db, sample_user):
    from app.domains.telegram import pending_actions

    p = await pending_actions.create(
        db, user_id=sample_user.id, payload={"action": "complete"},
        staged_attachment_ids=[], chat_id="x", telegram_message_id=1, ttl_seconds=3600,
    )
    await pending_actions.delete(db, p.id)
    loaded = await pending_actions.get(db, p.id)
    assert loaded is None
```

Run: `cd backend && pytest tests/domains/test_telegram_pending_actions.py -v`
Expected: FAIL.

---

## Task 25: PendingTelegramAction service — implement

**Files:**
- Create: `backend/app/domains/telegram/pending_actions.py`

- [ ] **Step 1: Implement**

```python
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.telegram.pending_actions_models import PendingTelegramAction


async def create(
    db: AsyncSession,
    *,
    user_id: str,
    payload: dict,
    staged_attachment_ids: list[str],
    chat_id: str,
    telegram_message_id: int,
    ttl_seconds: int = 3600,
) -> PendingTelegramAction:
    p = PendingTelegramAction(
        user_id=user_id,
        payload=payload,
        staged_attachment_ids=staged_attachment_ids,
        chat_id=chat_id,
        telegram_message_id=telegram_message_id,
        expires_at=datetime.now(UTC) + timedelta(seconds=ttl_seconds),
    )
    db.add(p)
    await db.flush()
    return p


async def get(db: AsyncSession, pending_id: str) -> PendingTelegramAction | None:
    result = await db.execute(
        select(PendingTelegramAction).where(PendingTelegramAction.id == pending_id)
    )
    return result.scalar_one_or_none()


async def get_active(db: AsyncSession, pending_id: str) -> PendingTelegramAction | None:
    p = await get(db, pending_id)
    if p is None:
        return None
    expires = p.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires <= datetime.now(UTC):
        return None
    return p


async def delete(db: AsyncSession, pending_id: str) -> None:
    p = await get(db, pending_id)
    if p is not None:
        await db.delete(p)
        await db.flush()
```

- [ ] **Step 2: Run tests**

Run: `cd backend && pytest tests/domains/test_telegram_pending_actions.py -v`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add backend/app/domains/telegram/pending_actions.py backend/tests/domains/test_telegram_pending_actions.py
git commit -m "feat(telegram): pending-action staging table service"
```

---

## Task 26: Telegram photo ingest — failing tests

**Files:**
- Create: `backend/tests/domains/test_telegram_photo_ingest.py`

- [ ] **Step 1: Failing tests**

```python
import pytest


class _FakeClient:
    async def get_file(self, file_id):
        return {"file_path": f"photos/{file_id}.jpg"}

    async def download_file(self, file_path):
        return b"fakebytes-" + file_path.encode()


@pytest.mark.asyncio
async def test_ingest_photos_uploads_and_returns_attachment_ids(db, sample_user, fake_gcs):
    from app.domains.telegram.photo_ingest import ingest_photos

    ids = await ingest_photos(
        db, sample_user.id, telegram_file_ids=["a", "b"], client=_FakeClient(),
    )
    assert len(ids) == 2
    assert len(fake_gcs.objects) == 2
    for obj_path, meta in fake_gcs.objects.items():
        assert obj_path.startswith(f"users/{sample_user.id}/comments/")
        assert meta["mime_type"] == "image/jpeg"
```

Run: `cd backend && pytest tests/domains/test_telegram_photo_ingest.py -v`
Expected: FAIL.

---

## Task 27: Telegram photo ingest — implement

**Files:**
- Create: `backend/app/domains/telegram/photo_ingest.py`

- [ ] **Step 1: Implement**

```python
import logging
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.comments import storage as comments_storage
from app.domains.comments.service import create_telegram_attachment

logger = logging.getLogger(__name__)


async def ingest_photos(
    db: AsyncSession,
    user_id: str,
    *,
    telegram_file_ids: list[str],
    client,
) -> list[str]:
    """Stream each Telegram photo to GCS and return the new CommentAttachment ids.

    Always uses image/jpeg as mime — Telegram returns JPEG for photo messages.
    """
    attachment_ids: list[str] = []
    for file_id in telegram_file_ids:
        info = await client.get_file(file_id)
        if info is None or "file_path" not in info:
            logger.warning("getFile failed file_id=%s", file_id)
            continue
        data = await client.download_file(info["file_path"])
        a_id = str(uuid.uuid4())
        gcs_object = f"users/{user_id}/comments/{a_id}/{uuid.uuid4()}.jpg"
        comments_storage.upload_bytes(
            gcs_object=gcs_object, data=data, mime_type="image/jpeg"
        )
        a = await create_telegram_attachment(
            db, user_id,
            gcs_object=gcs_object, mime_type="image/jpeg", size_bytes=len(data),
        )
        # Override generated id with our pre-allocated one for the path key consistency
        a.id = a_id
        await db.flush()
        attachment_ids.append(a.id)
    return attachment_ids
```

Note: the `a.id = a_id` after-the-fact mutation is awkward — clean it up by accepting `id` in `create_telegram_attachment`:

In `backend/app/domains/comments/service.py`, change `create_telegram_attachment`:

```python
async def create_telegram_attachment(
    db: AsyncSession,
    user_id: str,
    *,
    id: str | None = None,
    gcs_object: str,
    mime_type: str,
    size_bytes: int,
) -> CommentAttachment:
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
    db.add(a); await db.flush()
    return a
```

Then in `photo_ingest.py`, pass `id=a_id` and remove the post-hoc mutation.

- [ ] **Step 2: Run tests**

Run: `cd backend && pytest tests/domains/test_telegram_photo_ingest.py -v`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add backend/app/domains/telegram/photo_ingest.py backend/app/domains/comments/service.py backend/tests/domains/test_telegram_photo_ingest.py
git commit -m "feat(telegram): photo ingest streams Telegram photos to GCS"
```

---

# Phase 4 — Telegram inbound pipeline (reply + AI)

## Task 28: Reply-fast-path keyword classifier — failing tests

**Files:**
- Create: `backend/tests/domains/test_reply_classifier.py`

- [ ] **Step 1: Failing tests**

```python
import pytest


@pytest.mark.parametrize("text,expected", [
    ("done", "complete"),
    ("✅", "complete"),
    ("complete", "complete"),
    ("mark done", "complete"),
    ("skip", "skip"),
    ("skipped", "skip"),
    ("not today", "skip"),
])
def test_classify_keyword(text, expected):
    from app.domains.telegram.reply_classifier import classify_keyword

    result = classify_keyword(text)
    assert result is not None
    assert result["action"] == expected


def test_classify_keyword_returns_none_for_freeform():
    from app.domains.telegram.reply_classifier import classify_keyword

    assert classify_keyword("budget is only 10k for the redesign") is None
```

Run: `cd backend && pytest tests/domains/test_reply_classifier.py -v`
Expected: FAIL.

---

## Task 29: Reply-fast-path keyword classifier — implement

**Files:**
- Create: `backend/app/domains/telegram/reply_classifier.py`

- [ ] **Step 1: Implement**

```python
"""Tiny deterministic keyword classifier for reply-to-task fast path.

Returns None when the text doesn't match an unambiguous pattern, in which case
the caller should fall back to a classify-only LLM call.
"""

import re

_COMPLETE = {"done", "✅", "complete", "completed", "mark done", "finished"}
_SKIP = {"skip", "skipped", "not today"}


def classify_keyword(text: str) -> dict | None:
    norm = text.strip().lower()
    if not norm:
        return None
    if norm in _COMPLETE:
        return {"action": "complete"}
    if norm in _SKIP or norm.startswith("skip "):
        reason = None
        if norm.startswith("skip ") and len(norm) > 5:
            reason = text.strip()[5:]
        elif norm.startswith("skipped ") and len(norm) > 8:
            reason = text.strip()[8:]
        return {"action": "skip", "skip_reason": reason}
    return None
```

- [ ] **Step 2: Run tests**

Run: `cd backend && pytest tests/domains/test_reply_classifier.py -v`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add backend/app/domains/telegram/reply_classifier.py backend/tests/domains/test_reply_classifier.py
git commit -m "feat(telegram): keyword fast-path classifier for replies"
```

---

## Task 30: Reply LLM classifier — failing tests

**Files:**
- Create: `backend/tests/ai/test_reply_classifier_llm.py`

- [ ] **Step 1: Failing test**

```python
import pytest

from app.ai.llm import LiteLLMClient


class _FakeLLM(LiteLLMClient):
    def __init__(self, payload):
        self._payload = payload

    async def complete(self, *, system_prompt, user_prompt, response_model, temperature=0.0):
        return response_model.model_validate(self._payload)


@pytest.mark.asyncio
async def test_reply_llm_classifies_into_actions():
    from app.ai.reply_classifier_llm import classify_reply_with_llm

    fake = _FakeLLM({"actions": [{"action": "complete"}, {"action": "comment", "body": "receipt attached"}]})
    actions = await classify_reply_with_llm(
        fake, task_title="Pick up dry cleaning", task_status="confirmed",
        text="done, here's the receipt",
    )
    assert [a.action for a in actions] == ["complete", "comment"]
```

Run: `cd backend && pytest tests/ai/test_reply_classifier_llm.py -v`
Expected: FAIL — module not found.

---

## Task 31: Reply LLM classifier — implement

**Files:**
- Create: `backend/app/ai/reply_classifier_llm.py`

- [ ] **Step 1: Implement**

```python
"""Lightweight LLM call: 'classify this reply on a known task into actions'.

Used when the reply text doesn't match the keyword fast-path. The task is
already known, so this prompt only classifies intent — no candidate selection.
"""

from typing import Literal

from pydantic import BaseModel

from app.ai.llm import LiteLLMClient


class _ReplyAction(BaseModel):
    action: Literal["comment", "complete", "skip", "defer", "schedule"]
    body: str | None = None
    skip_reason: str | None = None
    defer_until: str | None = None
    defer_reason: str | None = None
    schedule_date: str | None = None
    schedule_time: str | None = None


class _ReplyClassification(BaseModel):
    actions: list[_ReplyAction]


_SYSTEM = """You classify a Telegram reply on a known task into one or more actions.
Choose actions from: comment, complete, skip, defer, schedule.
Return `comment` if intent is unclear or the message is informational.
A reply may contain multiple actions (e.g. "done, here's the receipt" = [complete, comment])."""


async def classify_reply_with_llm(
    llm: LiteLLMClient, *, task_title: str, task_status: str, text: str
) -> list[_ReplyAction]:
    user = f"Task: {task_title!r} (status: {task_status})\nReply: {text!r}\nReturn JSON {{actions: [...] }}."
    result = await llm.complete(
        user_prompt=user,
        system_prompt=_SYSTEM,
        response_model=_ReplyClassification,
        temperature=0.0,
    )
    return result.actions
```

**Adaptation note:** check `app/ai/llm.py` for the actual `LiteLLMClient.complete` signature — the existing call sites use kwargs like `user_prompt=user, system_prompt=system, response_model=..., temperature=0`. Match whichever signature is in use; do not modify `LiteLLMClient`.

- [ ] **Step 2: Run tests**

Run: `cd backend && pytest tests/ai/test_reply_classifier_llm.py -v`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add backend/app/ai/reply_classifier_llm.py backend/tests/ai/test_reply_classifier_llm.py
git commit -m "feat(ai): lightweight reply intent classifier (known task)"
```

---

## Task 32: Reply path orchestrator — failing tests

**Files:**
- Create: `backend/tests/test_telegram_reply_path.py`

- [ ] **Step 1: Failing tests**

```python
import pytest


@pytest.mark.asyncio
async def test_reply_with_keyword_done_marks_complete(db, sample_user, fake_gcs):
    from app.domains.tasks.models import Task
    from app.domains.telegram.inbound_reply import handle_reply

    t = Task(user_id=sample_user.id, title="Pick up dry cleaning", status="confirmed")
    db.add(t); await db.flush()

    actions = await handle_reply(
        db, user_id=sample_user.id, task=t, text="done", photo_attachment_ids=[],
        source_message_id="42", llm=None,
    )
    assert any(a["action"] == "complete" for a in actions)
    await db.refresh(t)
    assert t.status == "done"


@pytest.mark.asyncio
async def test_reply_with_photo_only_creates_comment(db, sample_user, fake_gcs):
    from app.domains.tasks.models import Task
    from app.domains.telegram.inbound_reply import handle_reply

    t = Task(user_id=sample_user.id, title="x", status="confirmed")
    db.add(t); await db.flush()

    # Pre-stage an attachment row as if photo_ingest already ran
    from app.domains.comments.service import create_telegram_attachment

    a = await create_telegram_attachment(
        db, sample_user.id, gcs_object="users/x/comments/y/z.jpg",
        mime_type="image/jpeg", size_bytes=100,
    )

    actions = await handle_reply(
        db, user_id=sample_user.id, task=t, text="", photo_attachment_ids=[a.id],
        source_message_id="42", llm=None,
    )
    assert [act["action"] for act in actions] == ["comment"]
    await db.refresh(a)
    assert a.comment_id is not None
```

Run: `cd backend && pytest tests/test_telegram_reply_path.py -v`
Expected: FAIL.

---

## Task 33: Reply path orchestrator — implement

**Files:**
- Create: `backend/app/domains/telegram/inbound_reply.py`

- [ ] **Step 1: Implement**

```python
"""Reply-to-task fast path.

Resolves which actions to dispatch when the user replies to a bot-sent task message.
Photos always become a comment; text is keyword-classified first, falling back to a
small LLM classifier call.
"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tasks.actions import apply_task_action
from app.domains.tasks.models import Task
from app.domains.telegram.reply_classifier import classify_keyword

logger = logging.getLogger(__name__)


async def handle_reply(
    db: AsyncSession,
    *,
    user_id: str,
    task: Task,
    text: str,
    photo_attachment_ids: list[str],
    source_message_id: str,
    llm,
) -> list[dict]:
    actions: list[dict] = []
    text_clean = (text or "").strip()

    # 1. Photos → always a comment with caption (or no body if no caption)
    if photo_attachment_ids:
        result = await apply_task_action(
            db, user_id,
            action="comment", target_task_id=task.id,
            confidence=1.0, auto_applied=True,
            payload={
                "body": text_clean or None,
                "source": "telegram_reply",
                "attachment_ids": photo_attachment_ids,
                "source_message_id": source_message_id,
            },
        )
        actions.append(result)
        # Photo + caption: do NOT also keyword-classify the caption — the photo
        # signals "this is evidence", not an instruction. Captions like "done"
        # would otherwise mark complete and lose the receipt context.
        return actions

    # 2. Pure text reply: keyword fast-path
    kw = classify_keyword(text_clean) if text_clean else None
    if kw is not None:
        result = await apply_task_action(
            db, user_id,
            action=kw["action"], target_task_id=task.id,
            confidence=1.0, auto_applied=True,
            payload={k: v for k, v in kw.items() if k != "action"},
        )
        actions.append(result)
        return actions

    # 3. Fallback: classify-only LLM
    if not text_clean or llm is None:
        # Empty reply or no LLM available → treat as a comment
        result = await apply_task_action(
            db, user_id,
            action="comment", target_task_id=task.id,
            confidence=1.0, auto_applied=True,
            payload={
                "body": text_clean or "(empty reply)",
                "source": "telegram_reply",
                "attachment_ids": [],
                "source_message_id": source_message_id,
            },
        )
        actions.append(result)
        return actions

    from app.ai.reply_classifier_llm import classify_reply_with_llm

    classified = await classify_reply_with_llm(
        llm, task_title=task.title, task_status=task.status, text=text_clean,
    )
    for a in classified:
        payload = a.model_dump(exclude={"action"}, exclude_none=True)
        if a.action == "comment":
            payload.setdefault("body", text_clean)
            payload["source"] = "telegram_reply"
            payload["source_message_id"] = source_message_id
            payload["attachment_ids"] = []
        result = await apply_task_action(
            db, user_id,
            action=a.action, target_task_id=task.id,
            confidence=1.0, auto_applied=True, payload=payload,
        )
        actions.append(result)
    return actions
```

- [ ] **Step 2: Run tests**

Run: `cd backend && pytest tests/test_telegram_reply_path.py -v`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add backend/app/domains/telegram/inbound_reply.py backend/tests/test_telegram_reply_path.py
git commit -m "feat(telegram): reply-to-task pipeline (photos / keywords / LLM)"
```

---

## Task 34: Confirmation message formatter

**Files:**
- Create: `backend/app/domains/telegram/action_messages.py`
- Create: `backend/tests/domains/test_action_messages.py`

- [ ] **Step 1: Failing tests**

```python
def test_format_complete():
    from app.domains.telegram.action_messages import format_action_confirmation

    msg = format_action_confirmation({"action": "complete", "title": "Pick up dry cleaning"})
    assert "Pick up dry cleaning" in msg
    assert "✓" in msg or "Marked done" in msg


def test_format_comment_with_attachments():
    from app.domains.telegram.action_messages import format_action_confirmation

    msg = format_action_confirmation(
        {"action": "comment", "title": "Pick up dry cleaning", "comment_id": "x", "attachment_count": 2}
    )
    assert "📎" in msg
    assert "Pick up dry cleaning" in msg
```

Run: `cd backend && pytest tests/domains/test_action_messages.py -v`
Expected: FAIL.

- [ ] **Step 2: Implement**

```python
def format_action_confirmation(detail: dict) -> str:
    action = detail.get("action")
    title = detail.get("title", "task")
    if action == "complete":
        return f"✓ Marked done: <b>{title}</b>"
    if action == "skip":
        reason = detail.get("reason")
        suffix = f" (reason: {reason})" if reason else ""
        return f"⏭ Skipped: <b>{title}</b>{suffix}"
    if action == "defer":
        until = detail.get("defer_until")
        return f"→ Deferred to {until}: <b>{title}</b>" if until else f"→ Deferred: <b>{title}</b>"
    if action == "schedule":
        sd = detail.get("schedule_date"); st = detail.get("schedule_time")
        when = f"{sd} {st}" if st else sd
        return f"📅 Scheduled: <b>{title}</b> at {when}"
    if action == "comment":
        return f"📎 Added to: <b>{title}</b>"
    return f"Updated: <b>{title}</b>"
```

- [ ] **Step 3: Run tests**

Run: `cd backend && pytest tests/domains/test_action_messages.py -v`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/app/domains/telegram/action_messages.py backend/tests/domains/test_action_messages.py
git commit -m "feat(telegram): action confirmation formatter"
```

---

## Task 35: Wire reply path into the webhook router

**Files:**
- Modify: `backend/app/domains/telegram/router.py`
- Create: `backend/tests/test_telegram_inbound_reply_e2e.py`

- [ ] **Step 1: End-to-end failing test (webhook handler in)**

```python
import pytest


@pytest.mark.asyncio
async def test_webhook_reply_to_task_marks_done(client, db, fake_gcs, monkeypatch):
    from app.config import settings
    from app.core.models import User
    from app.domains.settings.models import UserSettings
    from app.domains.tasks.models import Task
    from app.domains.telegram import outbound_messages

    monkeypatch.setattr(settings, "telegram_webhook_secret", "secret")

    u = User(email="tg@e.com", password_hash="x", name="TG"); db.add(u); await db.flush()
    s = UserSettings(user_id=u.id, telegram_chat_id="123"); db.add(s); await db.flush()
    t = Task(user_id=u.id, title="Pick up dry cleaning", status="confirmed")
    db.add(t); await db.flush()
    await outbound_messages.record(
        db, user_id=u.id, chat_id="123", message_id=99, task_id=t.id,
    )

    # Stub the telegram client to a no-op so no real network calls happen.
    from app.domains.telegram import outbound

    class _NopClient:
        async def send_message(self, **_): return {"message_id": 1}
        async def get_file(self, file_id): return None

    monkeypatch.setattr(outbound, "_client", _NopClient())
    monkeypatch.setattr(outbound, "get_telegram_client", lambda: _NopClient())

    payload = {
        "update_id": 1,
        "message": {
            "message_id": 100, "date": 0,
            "chat": {"id": 123, "type": "private"},
            "text": "done",
            "reply_to_message": {"message_id": 99, "date": 0, "chat": {"id": 123, "type": "private"}},
        },
    }
    r = await client.post(
        "/webhook/telegram",
        json=payload,
        headers={"X-Telegram-Bot-Api-Secret-Token": "secret"},
    )
    assert r.status_code == 200
    await db.refresh(t)
    assert t.status == "done"
```

Run: `cd backend && pytest tests/test_telegram_inbound_reply_e2e.py -v`
Expected: FAIL — webhook doesn't yet handle reply.

- [ ] **Step 2: Modify `_handle_message` in `router.py`**

Replace the body of `_handle_message` so it: (a) checks `reply_to_message`, (b) ingests photos if present, (c) dispatches via `handle_reply`, (d) sends formatted confirmations. Keep the existing free-form path as the `else` branch (still calls `process_message`):

```python
async def _handle_message(update: TelegramUpdate) -> None:
    message = update.message
    chat_id = str(message.chat.id)
    text = message.text or message.caption or ""
    photo_file_ids: list[str] = []
    if message.photo:
        photo_file_ids = [message.photo[-1].file_id]

    client = get_telegram_client()
    if client is None:
        return

    # Existing /start, /undo, link checks first (unchanged) — keep them above this point
    # ...

    async with get_async_session() as db:
        result = await db.execute(
            select(UserSettings).where(UserSettings.telegram_chat_id == chat_id)
        )
        settings_row = result.scalar_one_or_none()
        if settings_row is None:
            await client.send_message(chat_id=chat_id, text="Please link your Jarvis account first.")
            return

        # --- Reply-to-task fast path ---
        if message.reply_to_message:
            from app.domains.telegram import outbound_messages
            from app.domains.telegram.action_messages import format_action_confirmation
            from app.domains.telegram.inbound_reply import handle_reply
            from app.domains.telegram.photo_ingest import ingest_photos

            ob = await outbound_messages.lookup(
                db, chat_id=chat_id, message_id=message.reply_to_message.message_id,
            )
            if ob is not None and ob.user_id == settings_row.user_id:
                from app.ai.llm import LiteLLMClient
                from app.config import settings as app_settings
                from app.domains.tasks.service import get_task

                task = await get_task(db, settings_row.user_id, ob.task_id)
                if task is None:
                    await client.send_message(chat_id=chat_id, text="That task was deleted.")
                    return

                attachment_ids: list[str] = []
                if photo_file_ids:
                    attachment_ids = await ingest_photos(
                        db, settings_row.user_id,
                        telegram_file_ids=photo_file_ids, client=client,
                    )

                llm = (
                    LiteLLMClient(model=app_settings.simple_model, api_key=app_settings.llm_api_key)
                    if app_settings.llm_api_key else None
                )

                actions = await handle_reply(
                    db, user_id=settings_row.user_id, task=task, text=text,
                    photo_attachment_ids=attachment_ids,
                    source_message_id=str(message.message_id),
                    llm=llm,
                )
                # Hydrate title for formatting
                await db.refresh(task)
                for act in actions:
                    act.setdefault("title", task.title)
                    await client.send_message(chat_id=chat_id, text=format_action_confirmation(act))
                return
        # --- Free-form path (existing logic) ---
        if not text:
            await client.send_message(chat_id=chat_id, text="I only understand text or photo+caption for now.")
            return
        if len(text) > 2000:
            from app.domains.journal.service import append_entry
            await append_entry(db, settings_row.user_id, date.today(), text)
            await client.send_message(chat_id=chat_id, text="Noted ✓")
            return

        result = await process_message(
            db, settings_row.user_id, text, message_id=message.message_id, chat_id=chat_id,
        )

    if result.get("journal_appended"):
        await client.send_message(chat_id=chat_id, text="Noted ✓")
    elif result.get("items"):
        for item in result["items"]:
            await client.send_message(chat_id=chat_id, text=item["confirmation"])
    else:
        await client.send_message(chat_id=chat_id, text="Noted ✓")
```

Also: remove the early "I only understand text" guard at the very top of `telegram_webhook` so photo messages aren't rejected before we inspect them.

- [ ] **Step 3: Run E2E test**

Run: `cd backend && pytest tests/test_telegram_inbound_reply_e2e.py -v`
Expected: PASS.

- [ ] **Step 4: Run full Telegram test suite to catch regressions**

Run: `cd backend && pytest tests/ -k telegram -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/telegram/router.py backend/tests/test_telegram_inbound_reply_e2e.py
git commit -m "feat(telegram): wire reply-to-task fast path into webhook"
```

---

## Task 36: Record outbound message ↔ task on every task-related send

**Files:**
- Modify: `backend/app/domains/suggestions/service.py` (or wherever the task-creation outbound flows from)

- [ ] **Step 1: Find the outbound site**

Run: `grep -rn "send_message" backend/app/domains/ | grep -v test`

You're looking for the place where a task is created from Telegram and a confirmation goes back. In the current code that happens in `telegram/router.py:_handle_message` (existing path) which iterates `result["items"]` and sends each `item["confirmation"]`. The `result` comes from `process_message` in `telegram/inbound.py`, which returns the materialized items.

We need to capture the `message_id` returned by `send_message` and link it to the task — but only when the materialized item type is `task`. Modify `inbound.py`'s `process_message` to also return the materialized record's id, and modify `router.py` to record the outbound link.

- [ ] **Step 2: Modify `process_message` to include record_id**

In `backend/app/domains/telegram/inbound.py`, where each item is committed:

```python
        materialize_result = materialize_fn(db, user_id, pseudo_suggestion)
        # If the materializer returned a record, capture its id (varies per type)
        record_id = None
        if hasattr(materialize_result, "__await__"):
            materialize_result = await materialize_result
        if materialize_result is not None and hasattr(materialize_result, "id"):
            record_id = materialize_result.id
        committed_items.append(
            {
                "type": item.type,
                "body_text": item.body_text,
                "parsed_data": item.parsed_data,
                "confirmation": _format_confirmation(item),
                "record_id": record_id,
            }
        )
```

(Look at `_materialize_task` in `app/domains/suggestions/service.py` — confirm whether it returns the created `Task`. If not, modify it to `return task` at the end. Apply the same to other materializers if they don't already return their record.)

- [ ] **Step 3: Record outbound link in router**

In `backend/app/domains/telegram/router.py`, inside `_handle_message` after sending each confirmation:

```python
    elif result.get("items"):
        from app.domains.telegram import outbound_messages

        for item in result["items"]:
            sent = await client.send_message(chat_id=chat_id, text=item["confirmation"])
            if (
                item.get("type") == "task"
                and item.get("record_id")
                and sent and sent.get("message_id")
            ):
                async with get_async_session() as db2:
                    await outbound_messages.record(
                        db2,
                        user_id=settings_row.user_id,
                        chat_id=chat_id,
                        message_id=sent["message_id"],
                        task_id=item["record_id"],
                    )
                    await db2.commit()
```

- [ ] **Step 4: Manual smoke (deferred to manual verification phase)**

No new automated test for this — covered indirectly by the E2E reply test once you wire it together for the next phase. Move on.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/telegram/inbound.py backend/app/domains/telegram/router.py backend/app/domains/suggestions/service.py
git commit -m "feat(telegram): record outbound task message ↔ task_id mapping"
```

---

# Phase 5 — Free-form AI path (task_action extraction + disambiguation)

## Task 37: Active-task context loader

**Files:**
- Create: `backend/app/ai/active_tasks_context.py`
- Create: `backend/tests/ai/test_active_tasks_context.py`

- [ ] **Step 1: Failing test**

```python
import pytest


@pytest.mark.asyncio
async def test_active_tasks_returns_non_terminal_capped(db, sample_user):
    from app.ai.active_tasks_context import get_active_tasks_context
    from app.domains.tasks.models import Task

    for i in range(3):
        db.add(Task(user_id=sample_user.id, title=f"t{i}", status="confirmed"))
    db.add(Task(user_id=sample_user.id, title="done-one", status="done"))
    await db.flush()

    ctx = await get_active_tasks_context(db, sample_user.id, limit=10)
    titles = [c["title"] for c in ctx]
    assert "done-one" not in titles
    assert len(ctx) == 3
```

Run: `cd backend && pytest tests/ai/test_active_tasks_context.py -v`
Expected: FAIL.

- [ ] **Step 2: Implement**

```python
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tasks.models import Task

_ACTIVE_STATUSES = ("pending_review", "confirmed", "scheduled", "in_progress")


async def get_active_tasks_context(
    db: AsyncSession, user_id: str, *, limit: int = 50
) -> list[dict]:
    result = await db.execute(
        select(Task)
        .where(Task.user_id == user_id, Task.status.in_(_ACTIVE_STATUSES))
        .order_by(Task.updated_at.desc())
        .limit(limit)
    )
    return [
        {
            "id": t.id,
            "title": t.title,
            "status": t.status,
            "due_date": t.due_date.isoformat() if t.due_date else None,
            "scheduled_date": t.scheduled_date.isoformat() if t.scheduled_date else None,
        }
        for t in result.scalars().all()
    ]
```

- [ ] **Step 3: Run tests**

Run: `cd backend && pytest tests/ai/test_active_tasks_context.py -v`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/app/ai/active_tasks_context.py backend/tests/ai/test_active_tasks_context.py
git commit -m "feat(ai): active-tasks context loader for free-form extractor"
```

---

## Task 38: Extend extraction prompt with task_action examples

**Files:**
- Modify: `backend/app/ai/prompts.py`

- [ ] **Step 1: Read existing prompts**

Run: `cat backend/app/ai/prompts.py | head -200` to see how triage/extraction prompts are built. Look for `extraction_prompt` and `triage_prompt`.

- [ ] **Step 2: Extend `triage_prompt`**

Add `has_task_action: bool` to the triage output schema (already in `app/ai/schemas.py`'s `TriageResult`? if not, add it). Update the triage prompt's instructions to set `has_task_action=true` when the message references an existing task or asks to mutate one.

In `app/ai/schemas.py`, add to `TriageResult`:

```python
class TriageResult(BaseModel):
    has_tasks: bool = False
    has_fitness: bool = False
    has_nutrition: bool = False
    has_sleep: bool = False
    has_mental: bool = False
    has_events: bool = False
    has_goal_progress: bool = False
    has_task_action: bool = False
```

In `extraction_prompt`, add (when `has_task_action`) a section that includes the active task list and instructions:

```python
# Inside extraction_prompt, when triage["has_task_action"]:
TASK_ACTION_INSTRUCTIONS = """
If the user references an existing task (by title or a clear paraphrase),
return one or more `task_action` items in the items[] array.

Active tasks (id — title — status — due_date — scheduled_date):
{tasks_block}

For each task_action item, set:
- type: "task_action"
- parsed_data:
  - action: one of "comment" | "complete" | "skip" | "defer" | "schedule"
  - target_task_id: best match from the active tasks list, or null
  - target_confidence: 0.0..1.0 (1.0 = unambiguous title match)
  - candidate_task_ids: top 1-3 ids you considered
  - body / skip_reason / defer_until / defer_reason / schedule_date / schedule_time
    only when relevant to the action.

Examples:
- "mark pick up dry cleaning as done" → action=complete, target=...
- "skip the gym today" → action=skip, target=...
- "budget is only 10k for the redesign" → action=comment, body=...
- "push laundry to next monday" → action=defer, defer_until=YYYY-MM-DD
"""
```

Wire it into the assembled prompt only when `triage["has_task_action"]` is true. Format `tasks_block` from the active-tasks context list.

- [ ] **Step 3: Update `extraction_prompt` signature**

`extraction_prompt` should accept `active_tasks: list[dict]` (default `[]`). Pass it from the caller in `extraction.py`.

In `app/ai/extraction.py`, change `extract_from_triage` to accept and pass `active_tasks`. In `app/ai/extractors/generic.py`, also accept `active_tasks` and forward.

- [ ] **Step 4: Update extraction engine `run` to fetch active tasks**

In `app/ai/extraction.py`'s `run`, after triage:

```python
        active_tasks: list[dict] = []
        if triage.has_task_action:
            from app.ai.active_tasks_context import get_active_tasks_context
            # Caller must pass `db`; thread it through.
```

This requires plumbing a `db` argument through `engine.run`. The simplest way: change signature `run(text, *, db, user_id, goals=None, today=None)` and update all call sites (search with `grep -rn "engine.run\|engine\\.run" backend/app/`).

- [ ] **Step 5: Update all callers of `engine.run`**

Run: `grep -rn "engine.run\|\\.run(" backend/app/ | grep -v test`

Update each call to pass `db=db, user_id=user_id`. Likely sites: `app/domains/telegram/inbound.py`, `app/domains/suggestions/service.py` (in `reparse_suggestion`).

- [ ] **Step 6: Tests + smoke**

Run: `cd backend && pytest tests/ai/ -v`
Expected: all PASS. Fix any signature mismatch failures.

- [ ] **Step 7: Commit**

```bash
git add backend/app/ai/prompts.py backend/app/ai/schemas.py backend/app/ai/extraction.py backend/app/ai/extractors/generic.py backend/app/domains/telegram/inbound.py backend/app/domains/suggestions/service.py
git commit -m "feat(ai): add task_action extraction with active-task context"
```

---

## Task 39: task_action materializer in MATERIALIZE_MAP

**Files:**
- Modify: `backend/app/domains/suggestions/service.py`
- Create: `backend/tests/domains/test_task_action_materializer.py`

- [ ] **Step 1: Failing test**

```python
import pytest


@pytest.mark.asyncio
async def test_task_action_materializer_high_confidence_dispatches(db, sample_user, fake_gcs):
    from app.domains.suggestions.models import Suggestion
    from app.domains.suggestions.service import materialize_task_action_high_conf
    from app.domains.tasks.models import Task

    t = Task(user_id=sample_user.id, title="x", status="confirmed")
    db.add(t); await db.flush()

    s = Suggestion(
        user_id=sample_user.id, type="task_action", body_text="done with x",
        parsed_data={
            "action": "complete",
            "target_task_id": t.id,
            "target_confidence": 0.95,
            "candidate_task_ids": [t.id],
        },
        status="approved",
    )
    db.add(s); await db.flush()

    result = await materialize_task_action_high_conf(db, sample_user.id, s)
    assert result is True  # dispatched
    await db.refresh(t)
    assert t.status == "done"
```

Run: `cd backend && pytest tests/domains/test_task_action_materializer.py -v`
Expected: FAIL.

- [ ] **Step 2: Implement**

In `backend/app/domains/suggestions/service.py`, add:

```python
async def materialize_task_action_high_conf(db, user_id, suggestion) -> bool:
    """Returns True if dispatched, False if needs disambiguation (caller should stage).

    Threshold: confidence >= 0.75 AND exactly one candidate.
    """
    from app.domains.tasks.actions import apply_task_action

    parsed = suggestion.parsed_data or {}
    action = parsed.get("action")
    target = parsed.get("target_task_id")
    confidence = parsed.get("target_confidence", 0.0)
    candidates = parsed.get("candidate_task_ids") or []

    if action is None:
        return False

    if confidence >= 0.75 and target and len(candidates) <= 1:
        await apply_task_action(
            db, user_id,
            action=action, target_task_id=target,
            confidence=confidence, auto_applied=True,
            payload={
                "body": parsed.get("body"),
                "source": "telegram_ai",
                "ai_confidence": confidence,
                "attachment_ids": parsed.get("attachment_ids", []),
                "skip_reason": parsed.get("skip_reason"),
                "defer_until": parsed.get("defer_until"),
                "defer_reason": parsed.get("defer_reason"),
                "schedule_date": parsed.get("schedule_date"),
                "schedule_time": parsed.get("schedule_time"),
            },
        )
        return True
    return False
```

Add an entry to `MATERIALIZE_MAP`:

```python
    "task_action": ("task_action", "_async_task_action"),
```

In `approve_suggestion`, branch on `"_async_task_action"`:

```python
    if handler == "_async_task_action":
        dispatched = await materialize_task_action_high_conf(db, suggestion.user_id, suggestion)
        record = {"dispatched": dispatched}
```

- [ ] **Step 3: Run tests**

Run: `cd backend && pytest tests/domains/test_task_action_materializer.py -v`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/app/domains/suggestions/service.py backend/tests/domains/test_task_action_materializer.py
git commit -m "feat(suggestions): materialize task_action when AI is confident"
```

---

## Task 40: Disambiguation flow in inbound.py — failing test

**Files:**
- Create: `backend/tests/test_telegram_disambiguation.py`

- [ ] **Step 1: Failing test**

```python
import pytest


@pytest.mark.asyncio
async def test_low_confidence_creates_pending_action_with_buttons(db, sample_user, fake_gcs, monkeypatch):
    """When the extractor returns a task_action with confidence < 0.75 and multiple
    candidates, we stage a PendingTelegramAction and the bot would render inline keys."""

    from app.domains.suggestions.models import Suggestion
    from app.domains.suggestions.service import materialize_task_action_high_conf
    from app.domains.tasks.models import Task
    from app.domains.telegram.inbound_disambiguation import stage_pending_action

    t1 = Task(user_id=sample_user.id, title="redesign", status="confirmed")
    t2 = Task(user_id=sample_user.id, title="redesign sprint", status="confirmed")
    db.add_all([t1, t2]); await db.flush()

    s = Suggestion(
        user_id=sample_user.id, type="task_action", body_text="budget is 10k",
        parsed_data={
            "action": "comment",
            "target_task_id": None,
            "target_confidence": 0.4,
            "candidate_task_ids": [t1.id, t2.id],
            "body": "budget is 10k",
        },
        status="approved",
    )
    db.add(s); await db.flush()

    dispatched = await materialize_task_action_high_conf(db, sample_user.id, s)
    assert dispatched is False

    pending = await stage_pending_action(
        db,
        user_id=sample_user.id, suggestion=s, chat_id="123", telegram_message_id=42,
        candidate_titles={t1.id: t1.title, t2.id: t2.title},
        staged_attachment_ids=[],
    )
    assert pending["pending_id"]
    keyboard = pending["reply_markup"]
    cb_data = [btn["callback_data"] for row in keyboard["inline_keyboard"] for btn in row]
    assert any(d.startswith("act:") for d in cb_data)
    assert any(d == f"actcancel:{pending['pending_id']}" for d in cb_data)
```

Run: `cd backend && pytest tests/test_telegram_disambiguation.py -v`
Expected: FAIL.

---

## Task 41: Disambiguation staging — implement

**Files:**
- Create: `backend/app/domains/telegram/inbound_disambiguation.py`

- [ ] **Step 1: Implement**

```python
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.telegram import pending_actions


async def stage_pending_action(
    db: AsyncSession,
    *,
    user_id: str,
    suggestion,
    chat_id: str,
    telegram_message_id: int,
    candidate_titles: dict[str, str],
    staged_attachment_ids: list[str],
) -> dict:
    """Insert a PendingTelegramAction row and build an inline keyboard payload."""

    payload = dict(suggestion.parsed_data or {})
    payload["body_text"] = suggestion.body_text
    pending = await pending_actions.create(
        db, user_id=user_id, payload=payload,
        staged_attachment_ids=staged_attachment_ids,
        chat_id=chat_id, telegram_message_id=telegram_message_id,
        ttl_seconds=3600,
    )

    rows = []
    for cid in payload.get("candidate_task_ids", [])[:3]:
        title = candidate_titles.get(cid, cid)[:40]
        rows.append([{"text": title, "callback_data": f"act:{pending.id}:{cid}"}])
    rows.append([{"text": "Cancel", "callback_data": f"actcancel:{pending.id}"}])

    return {
        "pending_id": pending.id,
        "reply_markup": {"inline_keyboard": rows},
        "prompt": f"Which task does this go on? — {(payload.get('action') or 'action').title()}",
    }
```

- [ ] **Step 2: Run tests**

Run: `cd backend && pytest tests/test_telegram_disambiguation.py -v`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add backend/app/domains/telegram/inbound_disambiguation.py backend/tests/test_telegram_disambiguation.py
git commit -m "feat(telegram): stage pending task_action with inline keyboard"
```

---

## Task 42: Free-form pipeline integration

**Files:**
- Modify: `backend/app/domains/telegram/inbound.py`
- Create: `backend/tests/test_telegram_freeform_action.py`

- [ ] **Step 1: Failing E2E test**

```python
import pytest


@pytest.mark.asyncio
async def test_freeform_high_conf_action_auto_dispatches(client, db, fake_gcs, monkeypatch):
    """Stub the extraction engine to return a high-confidence task_action and assert
    the task moves to done."""
    from app.config import settings
    from app.core.models import User
    from app.domains.settings.models import UserSettings
    from app.domains.tasks.models import Task

    monkeypatch.setattr(settings, "telegram_webhook_secret", "secret")
    u = User(email="ff@e.com", password_hash="x", name="FF"); db.add(u); await db.flush()
    db.add(UserSettings(user_id=u.id, telegram_chat_id="500")); await db.flush()
    t = Task(user_id=u.id, title="Pick up dry cleaning", status="confirmed")
    db.add(t); await db.flush()

    from app.ai.extraction import ExtractionEngine
    from app.ai.schemas import ExtractedItem, FullExtractionResult, TriageResult

    async def fake_run(self, text, *, db=None, user_id=None, goals=None, today=None):
        return FullExtractionResult(items=[
            ExtractedItem(
                type="task_action", body_text=text,
                parsed_data={
                    "action": "complete",
                    "target_task_id": t.id,
                    "target_confidence": 0.95,
                    "candidate_task_ids": [t.id],
                },
            )
        ])

    monkeypatch.setattr(ExtractionEngine, "run", fake_run)

    from app.domains.telegram import outbound
    class _NopClient:
        async def send_message(self, **_): return {"message_id": 1}
        async def get_file(self, file_id): return None
    monkeypatch.setattr(outbound, "_client", _NopClient())
    monkeypatch.setattr(outbound, "get_telegram_client", lambda: _NopClient())

    payload = {
        "update_id": 1,
        "message": {
            "message_id": 200, "date": 0,
            "chat": {"id": 500, "type": "private"},
            "text": "mark pick up dry cleaning as done",
        },
    }
    r = await client.post(
        "/webhook/telegram", json=payload,
        headers={"X-Telegram-Bot-Api-Secret-Token": "secret"},
    )
    assert r.status_code == 200
    await db.refresh(t)
    assert t.status == "done"
```

Run: `cd backend && pytest tests/test_telegram_freeform_action.py -v`
Expected: FAIL.

- [ ] **Step 2: Update `process_message`**

In `backend/app/domains/telegram/inbound.py`, before the existing materialize loop:

```python
    from app.domains.suggestions.service import materialize_task_action_high_conf

    committed_items = []
    pending_actions_to_send: list[dict] = []

    for item in extraction.items:
        if item.type == "task_action":
            from app.domains.suggestions.models import Suggestion

            pseudo = Suggestion(
                user_id=user_id, input_source_id=input_source.id,
                type="task_action", body_text=item.body_text,
                parsed_data=item.parsed_data or {},
                status="approved",
            )
            db.add(pseudo); await db.flush()

            dispatched = await materialize_task_action_high_conf(db, user_id, pseudo)
            if dispatched:
                # Build a confirmation message
                from app.domains.tasks.service import get_task
                from app.domains.telegram.action_messages import format_action_confirmation

                target_id = (item.parsed_data or {}).get("target_task_id")
                task = await get_task(db, user_id, target_id) if target_id else None
                detail = {
                    "action": (item.parsed_data or {}).get("action"),
                    "title": task.title if task else "task",
                    **{k: v for k, v in (item.parsed_data or {}).items() if v is not None},
                }
                committed_items.append({
                    "type": "task_action", "body_text": item.body_text,
                    "parsed_data": item.parsed_data,
                    "confirmation": format_action_confirmation(detail),
                    "record_id": target_id,
                })
            else:
                # Need disambiguation — gather candidate titles for the keyboard
                candidate_ids = (item.parsed_data or {}).get("candidate_task_ids") or []
                from sqlalchemy import select
                from app.domains.tasks.models import Task
                rows = (await db.execute(
                    select(Task).where(Task.id.in_(candidate_ids), Task.user_id == user_id)
                )).scalars().all()
                titles = {r.id: r.title for r in rows}
                from app.domains.telegram.inbound_disambiguation import stage_pending_action
                pending = await stage_pending_action(
                    db, user_id=user_id, suggestion=pseudo,
                    chat_id=chat_id, telegram_message_id=message_id,
                    candidate_titles=titles, staged_attachment_ids=[],
                )
                pending_actions_to_send.append(pending)
            continue

        # ... existing materializer branch unchanged ...
```

And include `pending_actions_to_send` in the return:

```python
    return {
        "committed": len(committed_items),
        "journal_appended": False,
        "items": committed_items,
        "pending_actions": pending_actions_to_send,
    }
```

In `router.py`, after sending `result["items"]`:

```python
    for pending in result.get("pending_actions", []):
        await client.send_message(
            chat_id=chat_id, text=pending["prompt"], reply_markup=pending["reply_markup"],
        )
```

- [ ] **Step 3: Run tests**

Run: `cd backend && pytest tests/test_telegram_freeform_action.py -v`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/app/domains/telegram/inbound.py backend/app/domains/telegram/router.py backend/tests/test_telegram_freeform_action.py
git commit -m "feat(telegram): free-form task_action dispatch + disambiguation buttons"
```

---

## Task 43: Callback handler for `act:` and `actcancel:`

**Files:**
- Modify: `backend/app/domains/telegram/router.py`
- Create: `backend/tests/test_telegram_callback_dispatch.py`

- [ ] **Step 1: Failing test**

```python
import pytest


@pytest.mark.asyncio
async def test_callback_act_dispatches_pending(client, db, fake_gcs, monkeypatch):
    from app.config import settings
    from app.core.models import User
    from app.domains.settings.models import UserSettings
    from app.domains.tasks.models import Task
    from app.domains.telegram import pending_actions

    monkeypatch.setattr(settings, "telegram_webhook_secret", "secret")
    u = User(email="cb@e.com", password_hash="x", name="CB"); db.add(u); await db.flush()
    db.add(UserSettings(user_id=u.id, telegram_chat_id="900")); await db.flush()
    t = Task(user_id=u.id, title="t1", status="confirmed"); db.add(t); await db.flush()

    p = await pending_actions.create(
        db, user_id=u.id,
        payload={"action": "complete"},
        staged_attachment_ids=[], chat_id="900", telegram_message_id=999,
        ttl_seconds=3600,
    )

    from app.domains.telegram import outbound
    class _NopClient:
        async def send_message(self, **_): return {"message_id": 1}
        async def answer_callback_query(self, *_, **__): return True
        async def edit_message_text(self, **_): return True
    monkeypatch.setattr(outbound, "_client", _NopClient())
    monkeypatch.setattr(outbound, "get_telegram_client", lambda: _NopClient())

    payload = {
        "update_id": 1,
        "callback_query": {
            "id": "abc",
            "message": {
                "message_id": 1000, "date": 0,
                "chat": {"id": 900, "type": "private"},
            },
            "data": f"act:{p.id}:{t.id}",
        },
    }
    r = await client.post(
        "/webhook/telegram", json=payload,
        headers={"X-Telegram-Bot-Api-Secret-Token": "secret"},
    )
    assert r.status_code == 200
    await db.refresh(t)
    assert t.status == "done"
    # Pending row should be cleared
    assert await pending_actions.get(db, p.id) is None
```

Run: `cd backend && pytest tests/test_telegram_callback_dispatch.py -v`
Expected: FAIL.

- [ ] **Step 2: Extend `_handle_callback` in `router.py`**

Locate the existing `_handle_callback`. Add at the top, before the existing approve/dismiss branches:

```python
    data = update.callback_query.data or ""
    if data.startswith("act:"):
        _, pending_id, task_id = data.split(":", 2)
        async with get_async_session() as db:
            pending = await pending_actions.get_active(db, pending_id)
            if pending is None:
                await client.answer_callback_query(update.callback_query.id, text="Expired")
                return
            payload = dict(pending.payload or {})
            action = payload.get("action")
            attach_ids = pending.staged_attachment_ids or []
            try:
                detail = await apply_task_action(
                    db, pending.user_id,
                    action=action, target_task_id=task_id,
                    confidence=payload.get("target_confidence") or 0.0,
                    auto_applied=False,
                    payload={
                        **payload,
                        "source": "telegram_ai",
                        "attachment_ids": attach_ids,
                    },
                )
            finally:
                await pending_actions.delete(db, pending_id)
                await db.commit()
            from app.domains.tasks.service import get_task
            task = await get_task(db, pending.user_id, task_id)
            detail.setdefault("title", task.title if task else "task")
            await client.send_message(
                chat_id=str(update.callback_query.message.chat.id),
                text=format_action_confirmation(detail),
            )
        await client.answer_callback_query(update.callback_query.id)
        return

    if data.startswith("actcancel:"):
        _, pending_id = data.split(":", 1)
        async with get_async_session() as db:
            pending = await pending_actions.get(db, pending_id)
            if pending is not None:
                # Best-effort: delete any staged GCS attachments
                from app.domains.comments import storage
                from sqlalchemy import select
                from app.domains.comments.models import CommentAttachment
                if pending.staged_attachment_ids:
                    rows = (await db.execute(
                        select(CommentAttachment).where(
                            CommentAttachment.id.in_(pending.staged_attachment_ids)
                        )
                    )).scalars().all()
                    for a in rows:
                        try: storage.delete_object(a.gcs_object)
                        except Exception: pass
                        await db.delete(a)
                await pending_actions.delete(db, pending_id)
                await db.commit()
        await client.answer_callback_query(update.callback_query.id, text="Cancelled")
        return
```

Add the necessary imports at the top of `router.py`.

- [ ] **Step 3: Run tests**

Run: `cd backend && pytest tests/test_telegram_callback_dispatch.py -v`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/app/domains/telegram/router.py backend/tests/test_telegram_callback_dispatch.py
git commit -m "feat(telegram): inline-keyboard callback dispatches pending task_action"
```

---

# Phase 6 — Frontend

## Task 44: API + types

**Files:**
- Modify: `frontend/src/types/api.ts`
- Create: `frontend/src/api/comments.ts`

- [ ] **Step 1: Add types**

In `frontend/src/types/api.ts`, add:

```ts
export interface CommentAttachment {
  id: string;
  mime_type: string;
  width: number | null;
  height: number | null;
  size_bytes: number | null;
}

export interface Comment {
  id: string;
  task_id: string;
  body: string | null;
  source: "web" | "telegram_reply" | "telegram_ai";
  ai_confidence: number | null;
  created_at: string;
  updated_at: string;
  attachments: CommentAttachment[];
}
```

And add to the existing `Task` interface:

```ts
export interface Task {
  // ... existing fields
  comment_count: number;
}
```

- [ ] **Step 2: API client**

`frontend/src/api/comments.ts`:

```ts
import { apiFetch } from "./client";
import type { Comment } from "../types/api";

export async function listComments(taskId: string): Promise<Comment[]> {
  return apiFetch(`/api/tasks/${taskId}/comments`);
}

export async function createComment(
  taskId: string,
  body: string | null,
  attachmentIds: string[],
): Promise<Comment> {
  return apiFetch(`/api/tasks/${taskId}/comments`, {
    method: "POST",
    body: JSON.stringify({ body, attachment_ids: attachmentIds }),
  });
}

export async function updateComment(commentId: string, body: string): Promise<Comment> {
  return apiFetch(`/api/comments/${commentId}`, {
    method: "PATCH",
    body: JSON.stringify({ body }),
  });
}

export async function deleteComment(commentId: string): Promise<void> {
  await apiFetch(`/api/comments/${commentId}`, { method: "DELETE" });
}

export interface SignUpload {
  attachment_id: string;
  upload_url: string;
  gcs_object: string;
  expires_at: string;
}

export async function signUpload(
  filename: string, mimeType: string, sizeBytes: number,
): Promise<SignUpload> {
  return apiFetch(`/api/comments/attachments/sign-upload`, {
    method: "POST",
    body: JSON.stringify({ filename, mime_type: mimeType, size_bytes: sizeBytes }),
  });
}

export async function finalizeAttachment(attachmentId: string): Promise<void> {
  await apiFetch(`/api/comments/attachments/${attachmentId}/finalize`, { method: "POST" });
}

export async function viewUrl(attachmentId: string): Promise<{ url: string; expires_at: string }> {
  return apiFetch(`/api/comments/attachments/${attachmentId}/view-url`);
}

export function uploadFileToGcs(
  url: string, file: File, onProgress?: (pct: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url, true);
    xhr.setRequestHeader("Content-Type", file.type);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) onProgress((e.loaded / e.total) * 100);
    };
    xhr.onload = () => (xhr.status >= 200 && xhr.status < 300 ? resolve() : reject(new Error(`Upload failed: ${xhr.status}`)));
    xhr.onerror = () => reject(new Error("Upload network error"));
    xhr.send(file);
  });
}
```

- [ ] **Step 3: Smoke build**

Run: `cd frontend && npm run build`
Expected: build succeeds.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/types/api.ts frontend/src/api/comments.ts
git commit -m "feat(frontend): comments API client and types"
```

---

## Task 45: AttachmentThumb component

**Files:**
- Create: `frontend/src/components/AttachmentThumb.tsx`

- [ ] **Step 1: Implement**

```tsx
import { useEffect, useState } from "react";
import { viewUrl } from "../api/comments";
import type { CommentAttachment } from "../types/api";

interface Props {
  attachment: CommentAttachment;
  onClick?: () => void;
}

export function AttachmentThumb({ attachment, onClick }: Props) {
  const [url, setUrl] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    viewUrl(attachment.id).then((r) => {
      if (alive) setUrl(r.url);
    });
    return () => { alive = false; };
  }, [attachment.id]);

  if (!url) {
    return <div className="w-20 h-20 bg-gray-200 animate-pulse rounded" />;
  }
  return (
    <button
      onClick={onClick}
      className="w-20 h-20 rounded overflow-hidden border border-gray-200 hover:border-gray-400"
    >
      <img src={url} alt="attachment" className="w-full h-full object-cover" />
    </button>
  );
}
```

- [ ] **Step 2: Commit**

```bash
git add frontend/src/components/AttachmentThumb.tsx
git commit -m "feat(frontend): AttachmentThumb component"
```

---

## Task 46: AttachmentLightbox component

**Files:**
- Create: `frontend/src/components/AttachmentLightbox.tsx`

- [ ] **Step 1: Implement**

```tsx
import { useEffect, useState } from "react";
import { viewUrl } from "../api/comments";

interface Props {
  attachmentId: string;
  onClose: () => void;
}

export function AttachmentLightbox({ attachmentId, onClose }: Props) {
  const [url, setUrl] = useState<string | null>(null);

  useEffect(() => {
    viewUrl(attachmentId).then((r) => setUrl(r.url));
  }, [attachmentId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 bg-black/80 flex items-center justify-center z-50"
      onClick={onClose}
    >
      {url ? (
        <img
          src={url} alt="attachment"
          className="max-w-[90vw] max-h-[90vh] object-contain"
          onClick={(e) => e.stopPropagation()}
        />
      ) : (
        <div className="text-white">Loading…</div>
      )}
    </div>
  );
}
```

- [ ] **Step 2: Commit**

```bash
git add frontend/src/components/AttachmentLightbox.tsx
git commit -m "feat(frontend): AttachmentLightbox component"
```

---

## Task 47: CommentBubble component

**Files:**
- Create: `frontend/src/components/CommentBubble.tsx`

- [ ] **Step 1: Implement**

```tsx
import { useState } from "react";
import { deleteComment, updateComment } from "../api/comments";
import type { Comment } from "../types/api";
import { AttachmentLightbox } from "./AttachmentLightbox";
import { AttachmentThumb } from "./AttachmentThumb";

interface Props {
  comment: Comment;
  onChange: () => void;
}

function relativeTime(iso: string): string {
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

const SOURCE_LABEL: Record<Comment["source"], string> = {
  web: "web",
  telegram_reply: "telegram",
  telegram_ai: "telegram (ai)",
};

export function CommentBubble({ comment, onChange }: Props) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(comment.body ?? "");
  const [openId, setOpenId] = useState<string | null>(null);
  const editable = comment.source === "web";

  async function save() {
    await updateComment(comment.id, draft);
    setEditing(false);
    onChange();
  }
  async function remove() {
    if (!confirm("Delete this comment?")) return;
    await deleteComment(comment.id);
    onChange();
  }

  return (
    <div className="border border-gray-200 rounded p-3 group">
      <div className="flex items-center gap-2 text-xs text-gray-500 mb-2">
        <span>{relativeTime(comment.created_at)}</span>
        <span>·</span>
        <span>{SOURCE_LABEL[comment.source]}</span>
        {comment.ai_confidence !== null && (
          <span className="ml-1 px-1 rounded bg-amber-50 text-amber-700">
            ai {Math.round(comment.ai_confidence * 100)}%
          </span>
        )}
        <div className="ml-auto opacity-0 group-hover:opacity-100 flex gap-2">
          {editable && !editing && (
            <button onClick={() => setEditing(true)} className="text-xs">Edit</button>
          )}
          <button onClick={remove} className="text-xs text-red-600">Delete</button>
        </div>
      </div>

      {editing ? (
        <div className="space-y-2">
          <textarea
            value={draft} onChange={(e) => setDraft(e.target.value)}
            className="w-full border rounded p-2 text-sm"
            rows={3}
          />
          <div className="flex gap-2">
            <button onClick={save} className="text-xs bg-text-primary text-bg-page px-3 py-1 rounded">Save</button>
            <button onClick={() => { setEditing(false); setDraft(comment.body ?? ""); }} className="text-xs">Cancel</button>
          </div>
        </div>
      ) : (
        comment.body && <div className="text-sm whitespace-pre-wrap">{comment.body}</div>
      )}

      {comment.attachments.length > 0 && (
        <div className="flex gap-2 mt-2 flex-wrap">
          {comment.attachments.map((a) => (
            <AttachmentThumb key={a.id} attachment={a} onClick={() => setOpenId(a.id)} />
          ))}
        </div>
      )}

      {openId && <AttachmentLightbox attachmentId={openId} onClose={() => setOpenId(null)} />}
    </div>
  );
}
```

- [ ] **Step 2: Commit**

```bash
git add frontend/src/components/CommentBubble.tsx
git commit -m "feat(frontend): CommentBubble with inline edit + delete"
```

---

## Task 48: CommentComposer — failing test

**Files:**
- Create: `frontend/src/__tests__/components/CommentComposer.test.tsx`

- [ ] **Step 1: Failing test**

```tsx
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { CommentComposer } from "../../components/CommentComposer";

vi.mock("../../api/comments", async () => {
  return {
    signUpload: vi.fn(async () => ({
      attachment_id: "a1", upload_url: "https://fake/upload", gcs_object: "x",
      expires_at: new Date().toISOString(),
    })),
    uploadFileToGcs: vi.fn(async () => undefined),
    finalizeAttachment: vi.fn(async () => undefined),
    createComment: vi.fn(async () => ({ id: "c1" })),
  };
});

describe("CommentComposer", () => {
  it("posts text-only comment", async () => {
    const onPosted = vi.fn();
    render(<CommentComposer taskId="t1" onPosted={onPosted} />);
    fireEvent.change(screen.getByPlaceholderText(/add a comment/i), { target: { value: "hi" } });
    fireEvent.click(screen.getByText(/send/i));
    await waitFor(() => expect(onPosted).toHaveBeenCalled());
  });

  it("disables send while uploads in flight", async () => {
    render(<CommentComposer taskId="t1" onPosted={() => {}} />);
    const file = new File(["x"], "x.jpg", { type: "image/jpeg" });
    const input = screen.getByTestId("file-input") as HTMLInputElement;
    fireEvent.change(input, { target: { files: [file] } });
    // Send disabled until upload finishes; we can't easily await the queue here
    expect(screen.getByText(/send/i)).toBeDisabled();
  });
});
```

Run: `cd frontend && npm test -- --run src/__tests__/components/CommentComposer.test.tsx`
Expected: FAIL — module doesn't exist.

---

## Task 49: CommentComposer — implement

**Files:**
- Create: `frontend/src/components/CommentComposer.tsx`

- [ ] **Step 1: Implement**

```tsx
import { useRef, useState } from "react";
import { createComment, finalizeAttachment, signUpload, uploadFileToGcs } from "../api/comments";

interface Props {
  taskId: string;
  onPosted: () => void;
}

interface UploadItem {
  localId: string;
  file: File;
  progress: number;
  attachmentId?: string;
  status: "uploading" | "done" | "error";
  error?: string;
}

export function CommentComposer({ taskId, onPosted }: Props) {
  const [body, setBody] = useState("");
  const [uploads, setUploads] = useState<UploadItem[]>([]);
  const [posting, setPosting] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const inFlight = uploads.some((u) => u.status === "uploading");
  const canSend = !posting && !inFlight && (body.trim().length > 0 || uploads.some((u) => u.status === "done"));

  function addFiles(files: FileList | File[]) {
    const arr = Array.from(files);
    const items: UploadItem[] = arr.map((f) => ({
      localId: Math.random().toString(36).slice(2),
      file: f, progress: 0, status: "uploading",
    }));
    setUploads((prev) => [...prev, ...items]);
    items.forEach((it) => uploadOne(it));
  }

  async function uploadOne(item: UploadItem) {
    try {
      const sig = await signUpload(item.file.name, item.file.type, item.file.size);
      await uploadFileToGcs(sig.upload_url, item.file, (pct) =>
        setUploads((prev) => prev.map((u) => (u.localId === item.localId ? { ...u, progress: pct } : u))),
      );
      await finalizeAttachment(sig.attachment_id);
      setUploads((prev) =>
        prev.map((u) => (u.localId === item.localId ? { ...u, attachmentId: sig.attachment_id, status: "done", progress: 100 } : u)),
      );
    } catch (e) {
      setUploads((prev) =>
        prev.map((u) => (u.localId === item.localId ? { ...u, status: "error", error: (e as Error).message } : u)),
      );
    }
  }

  async function send() {
    setPosting(true);
    try {
      const ids = uploads.filter((u) => u.status === "done" && u.attachmentId).map((u) => u.attachmentId!);
      await createComment(taskId, body.trim() || null, ids);
      setBody("");
      setUploads([]);
      onPosted();
    } finally {
      setPosting(false);
    }
  }

  function onPaste(e: React.ClipboardEvent<HTMLTextAreaElement>) {
    const files: File[] = [];
    for (const item of e.clipboardData.items) {
      if (item.kind === "file") {
        const f = item.getAsFile();
        if (f) files.push(f);
      }
    }
    if (files.length > 0) {
      e.preventDefault();
      addFiles(files);
    }
  }

  function onDrop(e: React.DragEvent<HTMLDivElement>) {
    e.preventDefault();
    if (e.dataTransfer.files.length > 0) addFiles(e.dataTransfer.files);
  }

  return (
    <div className="border rounded p-2 space-y-2" onDragOver={(e) => e.preventDefault()} onDrop={onDrop}>
      <textarea
        value={body} onChange={(e) => setBody(e.target.value)} onPaste={onPaste}
        placeholder="Add a comment…"
        className="w-full text-sm border rounded p-2 resize-none"
        rows={2}
      />
      {uploads.length > 0 && (
        <div className="flex gap-2 flex-wrap">
          {uploads.map((u) => (
            <div key={u.localId} className="text-xs flex flex-col items-center w-20">
              <div className="w-20 h-20 bg-gray-100 rounded flex items-center justify-center">
                {u.status === "uploading" && <span>{Math.round(u.progress)}%</span>}
                {u.status === "done" && <span>✓</span>}
                {u.status === "error" && <button onClick={() => uploadOne(u)} className="text-red-600">retry</button>}
              </div>
              <span className="truncate w-20">{u.file.name}</span>
            </div>
          ))}
        </div>
      )}
      <div className="flex items-center gap-2">
        <input
          ref={fileRef} data-testid="file-input"
          type="file" accept="image/*" multiple hidden
          onChange={(e) => e.target.files && addFiles(e.target.files)}
        />
        <button type="button" onClick={() => fileRef.current?.click()} className="text-xs">📎 Attach</button>
        <button
          type="button" onClick={send} disabled={!canSend}
          className="ml-auto bg-text-primary text-bg-page px-3 py-1 rounded text-xs disabled:opacity-50"
        >
          Send
        </button>
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Run tests**

Run: `cd frontend && npm test -- --run src/__tests__/components/CommentComposer.test.tsx`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/CommentComposer.tsx frontend/src/__tests__/components/CommentComposer.test.tsx
git commit -m "feat(frontend): CommentComposer with paste/drop + signed-URL upload"
```

---

## Task 50: CommentThread component + test

**Files:**
- Create: `frontend/src/components/CommentThread.tsx`
- Create: `frontend/src/__tests__/components/CommentThread.test.tsx`

- [ ] **Step 1: Failing test**

```tsx
import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { CommentThread } from "../../components/CommentThread";

vi.mock("../../api/comments", () => ({
  listComments: vi.fn(async () => []),
}));

describe("CommentThread", () => {
  it("shows empty state", async () => {
    render(<CommentThread taskId="t1" />);
    await waitFor(() => expect(screen.getByText(/no comments yet/i)).toBeInTheDocument());
  });
});
```

Run: `cd frontend && npm test -- --run src/__tests__/components/CommentThread.test.tsx`
Expected: FAIL.

- [ ] **Step 2: Implement**

```tsx
import { useCallback, useEffect, useState } from "react";
import { listComments } from "../api/comments";
import type { Comment } from "../types/api";
import { CommentBubble } from "./CommentBubble";
import { CommentComposer } from "./CommentComposer";

interface Props { taskId: string; }

export function CommentThread({ taskId }: Props) {
  const [comments, setComments] = useState<Comment[] | null>(null);

  const reload = useCallback(async () => {
    setComments(await listComments(taskId));
  }, [taskId]);

  useEffect(() => { void reload(); }, [reload]);

  if (comments === null) {
    return <div className="text-sm text-gray-500">Loading…</div>;
  }

  return (
    <div className="space-y-3">
      {comments.length === 0 ? (
        <div className="text-sm text-gray-500">
          No comments yet. Add notes, photos, or send a Telegram message about this task.
        </div>
      ) : (
        <div className="space-y-2">
          {comments.map((c) => (
            <CommentBubble key={c.id} comment={c} onChange={reload} />
          ))}
        </div>
      )}
      <CommentComposer taskId={taskId} onPosted={reload} />
    </div>
  );
}
```

- [ ] **Step 3: Run tests**

Run: `cd frontend && npm test -- --run src/__tests__/components/CommentThread.test.tsx`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/CommentThread.tsx frontend/src/__tests__/components/CommentThread.test.tsx
git commit -m "feat(frontend): CommentThread with composer"
```

---

## Task 51: Embed CommentThread in TaskDetailModal

**Files:**
- Modify: `frontend/src/components/TaskDetailModal.tsx`

- [ ] **Step 1: Add to render**

In `TaskDetailModal.tsx`, find where the existing event log renders. Insert a `<CommentThread taskId={task.id} />` block between the field area and the events section. Add the import at top.

```tsx
import { CommentThread } from "./CommentThread";

// ... inside the JSX, between fields and events:
<div className="border-t pt-3 mt-3">
  <h3 className="text-xs font-semibold text-gray-500 uppercase mb-2">Comments</h3>
  <CommentThread taskId={task.id} />
</div>
```

- [ ] **Step 2: Smoke build**

Run: `cd frontend && npm run build`
Expected: build succeeds.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/TaskDetailModal.tsx
git commit -m "feat(frontend): show comment thread inside TaskDetailModal"
```

---

## Task 52: Comment count chip on TaskCard

**Files:**
- Modify: `frontend/src/components/TaskCard.tsx`
- Modify: `frontend/src/__tests__/components/TaskCard.test.tsx` (or create)

- [ ] **Step 1: Failing test**

If `TaskCard.test.tsx` exists, add a test inside its describe; otherwise create:

```tsx
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { TaskCard } from "../../components/TaskCard";

describe("TaskCard comment count chip", () => {
  it("shows chip when comment_count > 0", () => {
    const task = { id: "t1", title: "x", priority: 3, status: "confirmed", comment_count: 3 } as any;
    render(<TaskCard task={task} />);
    expect(screen.getByText(/💬 3/)).toBeInTheDocument();
  });

  it("hides chip when comment_count is 0", () => {
    const task = { id: "t1", title: "x", priority: 3, status: "confirmed", comment_count: 0 } as any;
    render(<TaskCard task={task} />);
    expect(screen.queryByText(/💬/)).not.toBeInTheDocument();
  });
});
```

Run: `cd frontend && npm test -- --run src/__tests__/components/TaskCard.test.tsx`
Expected: FAIL on the first case.

- [ ] **Step 2: Modify TaskCard**

In `TaskCard.tsx`, near where the priority badge or other chips render, add:

```tsx
{task.comment_count > 0 && (
  <span className="text-xs text-gray-500 ml-1">💬 {task.comment_count}</span>
)}
```

- [ ] **Step 3: Run tests**

Run: `cd frontend && npm test -- --run src/__tests__/components/TaskCard.test.tsx`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/TaskCard.tsx frontend/src/__tests__/components/TaskCard.test.tsx
git commit -m "feat(frontend): comment count chip on TaskCard"
```

---

# Phase 7 — Verification + manual smoke

## Task 53: Run full test suites + linter

- [ ] **Step 1: Backend full run**

Run: `cd backend && pytest -v`
Expected: 0 failures.

- [ ] **Step 2: Frontend full run**

Run: `cd frontend && npm test -- --run`
Expected: 0 failures.

- [ ] **Step 3: Lint**

Run: `make lint`
Expected: clean.

- [ ] **Step 4: If any failures, fix and re-run**

Don't proceed until both suites pass and lint is clean.

---

## Task 54: Manual UI verification

- [ ] **Step 1: Start dev**

Run: `make dev`

- [ ] **Step 2: Web flow**

In a browser at http://localhost:5173:
- Sign in.
- Open a task in TaskDetailModal.
- Type "test note" and click Send. Confirm it appears in the thread.
- Paste an image into the textarea. Confirm an upload chip appears, progress fills, and ✓ shows.
- Click Send. Confirm the comment appears with a thumbnail. Click thumbnail → lightbox opens. Esc closes.
- Confirm the parent task card now shows `💬 1`.

- [ ] **Step 3: Telegram reply flow**

(Requires a configured `TELEGRAM_BOT_TOKEN` + `GCS_COMMENTS_BUCKET`.)
- From the bot, create a task by sending a free-form task message ("buy milk tomorrow"). Wait for the bot's confirmation.
- Reply to the bot's confirmation with `done`. Confirm the task moves to `done` in the web UI.
- Reply to a different bot task message with a photo + caption "receipt". Confirm a comment with image appears in the modal.

- [ ] **Step 4: Telegram free-form action**

- Send the bot a free-form message like `mark buy milk as done`. Confirm the bot replies `✓ Marked done: buy milk` and the task is done.
- Send `budget is 10k for the redesign` when there's a task containing "redesign". Confirm either auto-attach (high confidence) or buttons. Tap a button if shown; verify the comment appears.

- [ ] **Step 5: If anything fails**

File a follow-up task in the plan with the failing flow's exact steps. Don't mark the plan complete until step 1-4 are clean.

---

## Task 55: Final commit

- [ ] **Step 1: Status check**

Run: `git status && git log --oneline -20`

Confirm all expected commits are present and there's no uncommitted residue.

- [ ] **Step 2: Done**

If everything is committed, the implementation is complete. Move to PR creation per `superpowers:finishing-a-development-branch`.

---

## Self-Review Notes (resolved inline)

- **Spec coverage:**
  - Task comments data model — Tasks 3–7
  - GCS storage + signed URLs — Tasks 9–11, 15
  - Endpoints — Tasks 14–15
  - `comment_count` on TaskResponse — Task 16
  - `task_action` schema + dispatcher + audit — Tasks 17–19
  - Reply-to-task fast path (keyword + LLM) — Tasks 28–35
  - Photo ingest from Telegram — Tasks 26–27
  - Free-form task_action with disambiguation — Tasks 37–43
  - Frontend modal thread + composer + count chip — Tasks 44–52
  - Manual verification — Task 54
- **Type consistency:** `apply_task_action` keyword args (`action`, `target_task_id`, `confidence`, `auto_applied`, `payload`) are identical across all callers (`actions.py`, `inbound_reply.py`, `materialize_task_action_high_conf`, callback handler in `router.py`). `CommentAttachment.id` is provided pre-allocated by `photo_ingest.py` via `create_telegram_attachment(id=...)` in Task 27.
- **Migration:** generated by `alembic --autogenerate` in Task 7, includes all 4 new tables.
- **Cron sweepers** (stale `pending_telegram_actions`, stale `uploaded=false` attachments) are intentionally deferred per the spec; the `get_active` accessor already returns `None` for expired rows so they're effectively ignored on read.

## Execution Handoff

**Plan complete and saved to `docs/superpowers/plans/2026-05-16-task-comments-and-actions.md`. Two execution options:**

**1. Subagent-Driven (recommended)** — fresh subagent per task, review between tasks, fast iteration.

**2. Inline Execution** — execute tasks in this session using executing-plans, batch execution with checkpoints.

**Which approach?**
