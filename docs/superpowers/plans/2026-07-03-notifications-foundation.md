# Notifications Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give Jarvis a single, restart-safe primitive to schedule a one-way alert with a deep-link and deliver it to an enrolled browser (Web Push) or Android device (FCM) via a minute-tick dispatch job — the pipe Pieces 3 & 4 will call.

**Architecture:** Add a `notifications` backend domain owning two tables (`notification_channels`, `notifications`) and a `NotificationService` (schedule / cancel_by_ref / send_now / channel CRUD). A single minute-tick APScheduler job (added to `app/core/scheduler.py`, mirroring `_gcal_ping_job`) scans due `pending` rows, fans out to `web_push` / `fcm` channel implementations, and flips status per-row with per-row exception swallowing. The frontend gets `public/sw.js` + a `useWebPush` hook. The Android app gains a `FirebaseMessagingService` subclass and token registration.

**Tech Stack:** FastAPI, SQLAlchemy async, Pydantic, Alembic, APScheduler, pywebpush, firebase-admin, React 19, TypeScript, service worker (Web Push API), Vitest, pytest.

---

## Codebase-specific corrections (read before starting)

The original brief assumed `backend/app/core/config.py` and a Gradle-based Android app. Both are **wrong** for this repo:
- **Config lives at `backend/app/config.py`** — the singleton is `from app.config import settings`.
- **The Android app is hand-rolled** (raw `javac` + `d8` via `build.sh`; **no Gradle**, no `build.gradle`). "Add firebase-messaging dep in build.gradle" is impossible — Firebase jars must go on the `build.sh` classpath instead (Task 13).
- Test fixtures are `client`, `db`, `sample_user`; there is no shared `auth_headers` fixture — each test file defines its own.

---

## File Structure

- Create: `backend/app/domains/notifications/__init__.py`
- Create: `backend/app/domains/notifications/models.py`
- Create: `backend/app/domains/notifications/schemas.py`
- Create: `backend/app/domains/notifications/service.py`
- Create: `backend/app/domains/notifications/channels/__init__.py`
- Create: `backend/app/domains/notifications/channels/web_push.py`
- Create: `backend/app/domains/notifications/channels/fcm.py`
- Create: `backend/app/domains/notifications/dispatch.py`
- Create: `backend/app/domains/notifications/router.py`
- Modify: `backend/app/config.py`
- Modify: `backend/app/core/scheduler.py`
- Modify: `backend/app/main.py`
- Modify: `backend/tests/conftest.py`
- Modify: `backend/pyproject.toml`
- Create: `backend/alembic/versions/2026_07_03_add_notifications.py`
- Create: `backend/tests/domains/test_notifications_service.py`
- Create: `backend/tests/domains/test_notifications_channels.py`
- Create: `backend/tests/domains/test_notifications_dispatch.py`
- Create: `backend/tests/domains/test_notifications_router.py`
- Create: `frontend/public/sw.js`
- Modify: `frontend/src/main.tsx`
- Create: `frontend/src/api/notifications.ts`
- Create: `frontend/src/hooks/useWebPush.ts`
- Create: `frontend/src/components/NotificationsPanel.tsx`
- Modify: `frontend/src/pages/Settings.tsx`
- Modify: `frontend/src/types/api.ts`
- Create: `frontend/src/__tests__/hooks/useWebPush.test.tsx`
- Modify: `mobile/android-wellbeing-app/AndroidManifest.xml`
- Modify: `mobile/android-wellbeing-app/build.sh`
- Create: `mobile/android-wellbeing-app/src/com/jarvis/wellbeing/JarvisMessagingService.java`
- Modify: `mobile/android-wellbeing-app/src/com/jarvis/wellbeing/MainActivity.java`

---

### Task 0: Prerequisites (non-code, documented setup)

**No files committed.** One-time setup the operator must complete. Cannot be tested in CI. The code no-ops cleanly when credentials are empty.

- [ ] **Step 1: Generate a VAPID keypair**

```bash
npx web-push generate-vapid-keys
```

Record the resulting `publicKey` and `privateKey`. Put them in `backend/.env` (never committed):

```
VAPID_PUBLIC_KEY=<base64url>
VAPID_PRIVATE_KEY=<base64url>
VAPID_SUBJECT=mailto:you@example.com
```

- [ ] **Step 2: Create a Firebase project and download the service account**

In the Firebase console: create a project → Project settings → Cloud Messaging → confirm enabled → Service accounts → "Generate new private key" → download `firebase-service-account.json`. Put the path in `backend/.env`:

```
FCM_CREDENTIALS_JSON=/absolute/path/to/firebase-service-account.json
```

---

### Task 1: Add backend dependencies

**Files:**
- Modify: `backend/pyproject.toml`

- [ ] **Step 1: Add `pywebpush` and `firebase-admin`**

```bash
cd backend && uv add pywebpush firebase-admin
```

- [ ] **Step 2: Verify they import**

```bash
cd backend && uv run python -c "import pywebpush, firebase_admin; print('ok')"
```

- [ ] **Step 3: Commit**

```bash
git add backend/pyproject.toml backend/uv.lock
git commit -m "chore: add pywebpush and firebase-admin for notifications"
```

---

### Task 2: Notification tables migration

**Files:**
- Create: `backend/alembic/versions/2026_07_03_add_notifications.py`
- Modify: `backend/tests/conftest.py`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/domains/test_notifications_service.py`:

```python
import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError


@pytest.mark.asyncio
async def test_notification_tables_exist(db):
    tables = await db.run_sync(lambda sync: inspect(sync.bind).get_table_names())
    assert "notification_channels" in tables
    assert "notifications" in tables


@pytest.mark.asyncio
async def test_notification_channel_token_is_unique_per_user(db):
    from app.domains.notifications.models import NotificationChannel

    db.add_all([
        NotificationChannel(user_id="u1", kind="web_push", token="t1"),
        NotificationChannel(user_id="u1", kind="web_push", token="t1"),
    ])
    with pytest.raises(IntegrityError):
        await db.flush()
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd backend && uv run pytest tests/domains/test_notifications_service.py -v
```

Expected: `ModuleNotFoundError: No module named 'app.domains.notifications'`.

- [ ] **Step 3: Create the migration**

```bash
cd backend && uv run alembic revision -m "add notifications tables"
```

Rename to `2026_07_03_add_notifications.py`, set `down_revision` to current head (`cd backend && uv run alembic heads`). Implement:

```python
"""add notifications tables

Revision ID: 2026_07_03_notifications
Revises: <HEAD>
Create Date: 2026-07-03
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_07_03_notifications"
down_revision: str | Sequence[str] | None = "<HEAD>"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notification_channels",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("token", sa.Text(), nullable=False),
        sa.Column("platform", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("user_id", "token", name="uq_notification_channels_user_token"),
    )
    op.create_index("ix_notification_channels_user", "notification_channels", ["user_id"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("kind", sa.String(64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("deep_link", sa.Text(), nullable=True),
        sa.Column("send_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("ref_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_notifications_status_send_at", "notifications", ["status", "send_at"])
    op.create_index("ix_notifications_ref_id", "notifications", ["ref_id"])


def downgrade() -> None:
    op.drop_index("ix_notifications_ref_id", table_name="notifications")
    op.drop_index("ix_notifications_status_send_at", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_notification_channels_user", table_name="notification_channels")
    op.drop_table("notification_channels")
```

- [ ] **Step 4: Apply migration + register model in conftest**

```bash
cd backend && uv run alembic upgrade head
```

In `backend/tests/conftest.py`, add (above `from app.main import app`):

```python
import app.domains.notifications.models  # noqa: F401
```

- [ ] **Step 5: Commit**

```bash
git add backend/alembic/versions/2026_07_03_add_notifications.py backend/tests/conftest.py
git commit -m "feat(notifications): add channels + notifications tables migration"
```

---

### Task 3: Models + schemas

**Files:**
- Create: `backend/app/domains/notifications/__init__.py`
- Create: `backend/app/domains/notifications/models.py`
- Create: `backend/app/domains/notifications/schemas.py`

- [ ] **Step 1: Implement the models**

`backend/app/domains/notifications/__init__.py`:
```python
"""Notifications domain — schedule + dispatch one-way alerts to enrolled devices."""
```

`backend/app/domains/notifications/models.py`:
```python
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base

CHANNEL_KINDS = ("web_push", "fcm")
NOTIFICATION_STATUSES = ("pending", "sent", "failed", "cancelled")


class NotificationChannel(Base):
    __tablename__ = "notification_channels"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    token: Mapped[str] = mapped_column(Text, nullable=False)
    platform: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    deep_link: Mapped[str | None] = mapped_column(Text, nullable=True)
    send_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", server_default="pending")
    ref_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
```

`backend/app/domains/notifications/schemas.py`:
```python
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.domains.notifications.models import NOTIFICATION_STATUSES


class NotificationChannelOut(BaseModel):
    id: str
    kind: str
    platform: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class EnrollChannelIn(BaseModel):
    kind: Literal["web_push", "fcm"]
    token: str = Field(..., min_length=1)
    platform: str | None = None


class NotificationOut(BaseModel):
    id: str
    kind: str
    payload: dict
    deep_link: str | None = None
    send_at: datetime
    status: Literal[tuple(NOTIFICATION_STATUSES)]
    ref_id: str | None = None
    sent_at: datetime | None = None

    model_config = {"from_attributes": True}


class VapidPublicKeyOut(BaseModel):
    public_key: str
```

- [ ] **Step 2: Run + lint + commit**

```bash
cd backend && uv run pytest tests/domains/test_notifications_service.py -v
cd backend && uv run ruff check app/domains/notifications && uv run ruff format app/domains/notifications
git add backend/app/domains/notifications backend/tests/domains/test_notifications_service.py
git commit -m "feat(notifications): models + schemas"
```

---

### Task 4: NotificationService

**Files:**
- Create: `backend/app/domains/notifications/service.py`
- Test: `backend/tests/domains/test_notifications_service.py`

**Interface:**
- `schedule(db, user_id, *, kind, title, body, deep_link, send_at, ref_id=None)` — creates pending; upserts on matching `(kind, ref_id)`.
- `cancel_by_ref(db, user_id, kind, ref_id) -> int`
- `send_now(db, user_id, *, kind, title, body, deep_link) -> Notification`
- `enroll_channel / list_channels / remove_channel`

- [ ] **Step 1: Write the failing service tests**

Append to `backend/tests/domains/test_notifications_service.py`:

```python
from datetime import UTC, datetime, timedelta


@pytest.mark.asyncio
async def test_schedule_creates_pending_row(db):
    from app.domains.notifications.service import schedule

    n = await schedule(
        db, "u1", kind="pre_session_nudge", title="t", body="b",
        deep_link="/planner", send_at=datetime.now(UTC) + timedelta(minutes=2),
    )
    assert n.status == "pending"
    assert n.payload == {"title": "t", "body": "b"}


@pytest.mark.asyncio
async def test_schedule_upserts_on_same_kind_and_ref_id(db):
    from app.domains.notifications.service import schedule

    a = await schedule(db, "u1", kind="k", title="a", body="b", deep_link="/p",
                       send_at=datetime.now(UTC), ref_id="r1")
    b = await schedule(db, "u1", kind="k", title="a2", body="b2", deep_link="/p2",
                       send_at=datetime.now(UTC), ref_id="r1")
    from app.domains.notifications.models import Notification
    from sqlalchemy import select
    rows = (await db.execute(select(Notification).where(Notification.user_id == "u1"))).scalars().all()
    statuses = [r.status for r in rows]
    assert "cancelled" in statuses
    assert statuses.count("pending") == 1


@pytest.mark.asyncio
async def test_cancel_by_ref_flips_pending_only(db):
    from app.domains.notifications.service import cancel_by_ref, schedule

    await schedule(db, "u1", kind="k", title="t", body="b", deep_link="/p",
                   send_at=datetime.now(UTC), ref_id="r1")
    assert await cancel_by_ref(db, "u1", "k", "r1") == 1
    assert await cancel_by_ref(db, "u1", "k", "r1") == 0


@pytest.mark.asyncio
async def test_send_now_uses_send_at_now(db):
    from app.domains.notifications.service import send_now

    n = await send_now(db, "u1", kind="post_session_ping", title="t", body="b", deep_link="/p")
    assert n.status == "pending"
    assert abs((datetime.now(UTC) - n.send_at).total_seconds()) < 5


@pytest.mark.asyncio
async def test_enroll_channel_upserts_on_user_token(db):
    from app.domains.notifications.service import enroll_channel, list_channels

    a = await enroll_channel(db, "u1", kind="web_push", token="sub-1", platform="chrome-mac")
    b = await enroll_channel(db, "u1", kind="web_push", token="sub-1", platform="chrome-mac")
    assert a.id == b.id
    chs = await list_channels(db, "u1")
    assert [c.token for c in chs] == ["sub-1"]
```

- [ ] **Step 2: Run to confirm fail**

```bash
cd backend && uv run pytest tests/domains/test_notifications_service.py -v
```

- [ ] **Step 3: Implement the service**

Create `backend/app/domains/notifications/service.py`:

```python
"""NotificationService — the only API Pieces 3 & 4 need."""
from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.notifications.models import Notification, NotificationChannel

logger = logging.getLogger(__name__)


def _validate_payload(title: str, body: str) -> dict:
    if not title or not title.strip():
        raise ValueError("title must be non-empty")
    if not body or not body.strip():
        raise ValueError("body must be non-empty")
    return {"title": title, "body": body}


async def schedule(
    db: AsyncSession, user_id: str, *, kind: str, title: str, body: str,
    deep_link: str, send_at: datetime, ref_id: str | None = None,
) -> Notification:
    """Create a pending notification; upsert on (kind, ref_id) for pending rows."""
    payload = _validate_payload(title, body)
    if ref_id is not None:
        await db.execute(
            update(Notification).where(
                Notification.user_id == user_id, Notification.kind == kind,
                Notification.ref_id == ref_id, Notification.status == "pending",
            ).values(status="cancelled")
        )
    n = Notification(user_id=user_id, kind=kind, payload=payload, deep_link=deep_link,
                    send_at=send_at, ref_id=ref_id)
    db.add(n)
    await db.flush()
    return n


async def cancel_by_ref(db: AsyncSession, user_id: str, kind: str, ref_id: str) -> int:
    result = await db.execute(
        update(Notification).where(
            Notification.user_id == user_id, Notification.kind == kind,
            Notification.ref_id == ref_id, Notification.status == "pending",
        ).values(status="cancelled")
    )
    return result.rowcount or 0


async def send_now(
    db: AsyncSession, user_id: str, *, kind: str, title: str, body: str, deep_link: str,
) -> Notification:
    return await schedule(db, user_id, kind=kind, title=title, body=body,
                          deep_link=deep_link, send_at=datetime.now(UTC))


async def enroll_channel(
    db: AsyncSession, user_id: str, *, kind: str, token: str, platform: str | None = None,
) -> NotificationChannel:
    existing = await db.scalar(
        select(NotificationChannel).where(
            NotificationChannel.user_id == user_id, NotificationChannel.token == token,
        )
    )
    if existing is not None:
        existing.kind = kind
        if platform is not None:
            existing.platform = platform
        await db.flush()
        return existing
    ch = NotificationChannel(user_id=user_id, kind=kind, token=token, platform=platform)
    db.add(ch)
    await db.flush()
    return ch


async def list_channels(db: AsyncSession, user_id: str) -> list[NotificationChannel]:
    result = await db.execute(
        select(NotificationChannel).where(NotificationChannel.user_id == user_id)
        .order_by(NotificationChannel.created_at)
    )
    return list(result.scalars().all())


async def remove_channel(db: AsyncSession, user_id: str, channel_id: str) -> bool:
    ch = await db.scalar(
        select(NotificationChannel).where(
            NotificationChannel.id == channel_id, NotificationChannel.user_id == user_id,
        )
    )
    if ch is None:
        return False
    await db.delete(ch)
    await db.flush()
    return True
```

- [ ] **Step 4: Run + lint + commit**

```bash
cd backend && uv run pytest tests/domains/test_notifications_service.py -v
cd backend && uv run ruff check app/domains/notifications/service.py && uv run ruff format app/domains/notifications/service.py
git add backend/app/domains/notifications/service.py backend/tests/domains/test_notifications_service.py
git commit -m "feat(notifications): NotificationService schedule/cancel/send/channel CRUD"
```

---

### Task 5: Channel implementations (web_push, fcm)

**Files:**
- Create: `backend/app/domains/notifications/channels/__init__.py`
- Create: `backend/app/domains/notifications/channels/web_push.py`
- Create: `backend/app/domains/notifications/channels/fcm.py`
- Test: `backend/tests/domains/test_notifications_channels.py`

- [ ] **Step 1: Write the failing channel tests (mocked)**

Create `backend/tests/domains/test_notifications_channels.py`:

```python
import pytest
from unittest.mock import MagicMock, patch


class _FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code


@pytest.mark.asyncio
async def test_web_push_send_calls_pywebpush_with_json_payload():
    from app.domains.notifications.channels import web_push

    with patch.object(web_push, "webpush", MagicMock()) as m:
        await web_push.send(
            '{"endpoint":"https://x","keys":{"p256dh":"a","auth":"b"}}',
            title="t", body="b", deep_link="/planner",
        )
    sent = m.call_args.kwargs["message"]
    assert '"title": "t"' in sent
    assert '"url": "/planner"' in sent


@pytest.mark.asyncio
async def test_web_push_send_raises_subscription_expired_on_410():
    from pywebpush import WebPushException
    from app.domains.notifications.channels import web_push
    from app.domains.notifications.channels.web_push import SubscriptionExpired

    err = WebPushException("gone", response=_FakeResponse(410))
    with patch.object(web_push, "webpush", MagicMock(side_effect=err)):
        with pytest.raises(SubscriptionExpired):
            await web_push.send("{}", title="t", body="b", deep_link="/p")


@pytest.mark.asyncio
async def test_fcm_send_builds_message_with_notification_and_url_data():
    from app.domains.notifications.channels import fcm

    with patch.object(fcm, "messaging", MagicMock()) as messaging:
        messaging.Message = MagicMock()
        messaging.send = MagicMock(return_value="msg-id")
        await fcm.send("device-token", title="t", body="b", deep_link="/planner")
    kwargs = messaging.Message.call_args.kwargs
    assert kwargs["token"] == "device-token"
    assert kwargs["data"] == {"url": "/planner"}
```

- [ ] **Step 2: Run to confirm fail**

```bash
cd backend && uv run pytest tests/domains/test_notifications_channels.py -v
```

- [ ] **Step 3: Implement the channels**

`backend/app/domains/notifications/channels/__init__.py`:
```python
"""Channel senders. Each knows how to interpret its opaque token."""
```

`backend/app/domains/notifications/channels/web_push.py`:
```python
"""Web Push channel via pywebpush + VAPID."""
from __future__ import annotations

import json
import logging

from pywebpush import WebPushException, webpush

from app.config import settings

logger = logging.getLogger(__name__)


class SubscriptionExpired(Exception):
    """Raised when the push endpoint returns 404/410 — caller should drop the channel."""


async def send(subscription_json: str, *, title: str, body: str, deep_link: str) -> None:
    payload = json.dumps({"title": title, "body": body, "url": deep_link})
    try:
        webpush(
            subscription_info=json.loads(subscription_json),
            data=payload,
            vapid_private_key=settings.vapid_private_key,
            vapid_claims={"sub": settings.vapid_subject},
        )
    except WebPushException as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status in (404, 410):
            raise SubscriptionExpired() from exc
        logger.exception("webpush failed: %s", exc)
        raise
```

`backend/app/domains/notifications/channels/fcm.py`:
```python
"""FCM channel via firebase-admin."""
from __future__ import annotations

import logging

import firebase_admin
from firebase_admin import credentials, messaging

from app.config import settings

logger = logging.getLogger(__name__)
_initialised = False


def _ensure_initialised() -> None:
    global _initialised
    if _initialised:
        return
    path = settings.fcm_credentials_json
    if path:
        firebase_admin.initialize_app(credentials.Certificate(path))
    _initialised = True


async def send(token: str, *, title: str, body: str, deep_link: str) -> None:
    if not settings.fcm_credentials_json:
        logger.warning("FCM credentials not configured; skipping send")
        return
    _ensure_initialised()
    message = messaging.Message(
        notification=messaging.Notification(title=title, body=body),
        data={"url": deep_link},
        token=token,
    )
    messaging.send(message, dry_run=False)
```

- [ ] **Step 4: Run + lint + commit**

```bash
cd backend && uv run pytest tests/domains/test_notifications_channels.py -v
cd backend && uv run ruff check app/domains/notifications/channels && uv run ruff format app/domains/notifications/channels
git add backend/app/domains/notifications/channels backend/tests/domains/test_notifications_channels.py
git commit -m "feat(notifications): web_push + fcm channel senders"
```

---

### Task 6: Config additions

**Files:**
- Modify: `backend/app/config.py`

- [ ] **Step 1: Add the settings**

In `backend/app/config.py`, add inside `class Settings(BaseSettings):`:

```python
    # --- Notifications (Foundation B) ---
    # VAPID keypair for Web Push. Generate with `npx web-push generate-vapid-keys`.
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = ""  # mailto: or https: URL identifying the sender
    # Absolute path to a Firebase service-account JSON for FCM. Empty = FCM disabled.
    fcm_credentials_json: str = ""
```

- [ ] **Step 2: Verify**

```bash
cd backend && uv run python -c "from app.config import settings; print(settings.vapid_public_key, settings.fcm_credentials_json)"
```

- [ ] **Step 3: Commit**

```bash
git add backend/app/config.py
git commit -m "feat(notifications): VAPID + FCM settings"
```

---

### Task 7: Dispatch job

**Files:**
- Create: `backend/app/domains/notifications/dispatch.py`
- Modify: `backend/app/core/scheduler.py`
- Test: `backend/tests/domains/test_notifications_dispatch.py`

**Dispatch contract:** query pending where send_at<=now → fan out to channels via asyncio.gather → mark sent if ≥1 succeeded, failed if all failed → delete stale web subscriptions (410). Swallow per-row exceptions.

- [ ] **Step 1: Write the failing dispatch tests**

Create `backend/tests/domains/test_notifications_dispatch.py`:

```python
import pytest
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch


async def _seed_pending(db, user_id="u1", send_at=None, channels=True):
    from app.domains.notifications.models import Notification, NotificationChannel
    from app.domains.notifications.service import schedule

    n = await schedule(
        db, user_id, kind="pre_session_nudge", title="t", body="b",
        deep_link="/planner", send_at=send_at or datetime.now(UTC),
    )
    if channels:
        db.add(NotificationChannel(
            user_id=user_id, kind="web_push",
            token='{"endpoint":"https://x","keys":{"p256dh":"a","auth":"b"}}',
        ))
        await db.flush()
    return n


@pytest.mark.asyncio
async def test_dispatch_marks_sent_when_any_channel_succeeds(db):
    from app.domains.notifications import dispatch

    n = await _seed_pending(db)
    with patch.object(dispatch.web_push, "send", AsyncMock()):
        await dispatch.dispatch_due(db)
    await db.refresh(n)
    assert n.status == "sent"
    assert n.sent_at is not None


@pytest.mark.asyncio
async def test_dispatch_marks_failed_when_all_channels_fail(db):
    from app.domains.notifications import dispatch

    n = await _seed_pending(db)
    with patch.object(dispatch.web_push, "send", AsyncMock(side_effect=RuntimeError("boom"))):
        await dispatch.dispatch_due(db)
    await db.refresh(n)
    assert n.status == "failed"


@pytest.mark.asyncio
async def test_dispatch_drops_stale_web_subscription_on_410(db):
    from app.domains.notifications import dispatch
    from app.domains.notifications.channels.web_push import SubscriptionExpired

    await _seed_pending(db)
    with patch.object(dispatch.web_push, "send", AsyncMock(side_effect=SubscriptionExpired())):
        await dispatch.dispatch_due(db)
    from app.domains.notifications.models import NotificationChannel
    from sqlalchemy import select
    leftover = (await db.execute(
        select(NotificationChannel).where(NotificationChannel.user_id == "u1")
    )).scalars().all()
    assert leftover == []


@pytest.mark.asyncio
async def test_dispatch_skips_not_yet_due(db):
    from app.domains.notifications import dispatch

    await _seed_pending(db, send_at=datetime.now(UTC) + timedelta(hours=1))
    with patch.object(dispatch.web_push, "send", AsyncMock()) as m:
        await dispatch.dispatch_due(db)
    assert not m.called


def test_dispatch_job_registered_minute_tick():
    from app.core.scheduler import register_jobs, scheduler
    from apscheduler.triggers.cron import CronTrigger

    register_jobs()
    job = scheduler.get_job("notifications_dispatch")
    assert job is not None
    assert isinstance(job.trigger, CronTrigger)
    assert job.max_instances == 1
    assert job.coalesce is True


@pytest.mark.asyncio
async def test_dispatch_job_swallows_errors(monkeypatch):
    from app.core.scheduler import _dispatch_notifications_job
    from app.domains.notifications import dispatch

    async def _boom(db):
        raise RuntimeError("boom")

    monkeypatch.setattr(dispatch, "dispatch_due", _boom)
    await _dispatch_notifications_job()  # must NOT raise
```

- [ ] **Step 2: Run to confirm fail**

```bash
cd backend && uv run pytest tests/domains/test_notifications_dispatch.py -v
```

- [ ] **Step 3: Implement dispatch.py**

Create `backend/app/domains/notifications/dispatch.py`:

```python
"""Minute-tick dispatch: find due pending notifications, fan out to channels."""
from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.notifications.channels import fcm, web_push
from app.domains.notifications.channels.web_push import SubscriptionExpired
from app.domains.notifications.models import Notification, NotificationChannel

logger = logging.getLogger(__name__)


async def _send_one(channel: NotificationChannel, *, title: str, body: str, deep_link: str) -> bool:
    if channel.kind == "web_push":
        await web_push.send(channel.token, title=title, body=body, deep_link=deep_link)
        return True
    if channel.kind == "fcm":
        await fcm.send(channel.token, title=title, body=body, deep_link=deep_link)
        return True
    logger.warning("unknown channel kind %s", channel.kind)
    return False


async def dispatch_due(db: AsyncSession) -> None:
    now = datetime.now(UTC)
    rows = (await db.execute(
        select(Notification).where(
            Notification.status == "pending", Notification.send_at <= now
        )
    )).scalars().all()
    for n in rows:
        try:
            channels = (await db.execute(
                select(NotificationChannel).where(NotificationChannel.user_id == n.user_id)
            )).scalars().all()
            stale_ids: list[str] = []
            results = await asyncio.gather(
                *[_send_one(c, title=n.payload["title"], body=n.payload["body"],
                            deep_link=n.deep_link or "") for c in channels],
                return_exceptions=True,
            )
            for ch, res in zip(channels, results, strict=False):
                if isinstance(res, SubscriptionExpired):
                    stale_ids.append(ch.id)
            if stale_ids:
                await db.execute(
                    delete(NotificationChannel).where(NotificationChannel.id.in_(stale_ids))
                )
            n.status = "sent" if any(r is True for r in results) else "failed"
            n.sent_at = now
            await db.flush()
        except Exception:
            logger.exception("dispatch failed for notification %s", n.id)
```

- [ ] **Step 4: Wire the dispatch job into the scheduler**

In `backend/app/core/scheduler.py`, add:

```python
async def _dispatch_notifications_job() -> None:
    """Minute-tick notification dispatcher. Swallows all exceptions."""
    try:
        from app.core.db import async_session
        from app.domains.notifications.dispatch import dispatch_due

        async with async_session() as db:
            await dispatch_due(db)
            await db.commit()
    except Exception:
        logger.exception("Notifications dispatch job failed")
```

In `register_jobs()`, add after the `gcal_ping` job:

```python
    scheduler.add_job(
        _dispatch_notifications_job,
        trigger=CronTrigger.from_crontab("* * * * *"),
        id="notifications_dispatch",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
```

- [ ] **Step 5: Run + lint + commit**

```bash
cd backend && uv run pytest tests/domains/test_notifications_dispatch.py -v
cd backend && uv run ruff check app/domains/notifications/dispatch.py app/core/scheduler.py && uv run ruff format app/domains/notifications/dispatch.py app/core/scheduler.py
git add backend/app/domains/notifications/dispatch.py backend/app/core/scheduler.py backend/tests/domains/test_notifications_dispatch.py
git commit -m "feat(notifications): minute-tick dispatch job with stale-subscription cleanup"
```

---

### Task 8: Endpoints

**Files:**
- Create: `backend/app/domains/notifications/router.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/domains/test_notifications_router.py`

**Endpoints:** `POST /api/notifications/enroll`, `GET /channels`, `DELETE /channels/{id}`, `GET /vapid-public-key`.

- [ ] **Step 1: Write the failing router tests**

Create `backend/tests/domains/test_notifications_router.py`:

```python
import itertools
import pytest

_emails = itertools.count()


async def _auth_headers(client):
    r = await client.post(
        "/api/auth/register",
        json={"email": f"n{next(_emails)}@e.com", "password": "secret123", "name": "N"},
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.mark.asyncio
async def test_enroll_then_list_channels(client):
    headers = await _auth_headers(client)
    r = await client.post(
        "/api/notifications/enroll", headers=headers,
        json={"kind": "web_push", "token": '{"endpoint":"https://x"}', "platform": "chrome-mac"},
    )
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    r2 = await client.get("/api/notifications/channels", headers=headers)
    assert [c["id"] for c in r2.json()] == [cid]


@pytest.mark.asyncio
async def test_delete_channel(client):
    headers = await _auth_headers(client)
    cid = (await client.post("/api/notifications/enroll", headers=headers,
            json={"kind": "fcm", "token": "tok-1"})).json()["id"]
    d = await client.delete(f"/api/notifications/channels/{cid}", headers=headers)
    assert d.status_code == 200


@pytest.mark.asyncio
async def test_vapid_public_key(client):
    headers = await _auth_headers(client)
    r = await client.get("/api/notifications/vapid-public-key", headers=headers)
    assert r.status_code == 200
    assert "public_key" in r.json()


@pytest.mark.asyncio
async def test_enroll_rejects_empty_token(client):
    headers = await _auth_headers(client)
    r = await client.post("/api/notifications/enroll", headers=headers,
                          json={"kind": "web_push", "token": ""})
    assert r.status_code == 422
```

- [ ] **Step 2: Run to confirm fail (404)**

```bash
cd backend && uv run pytest tests/domains/test_notifications_router.py -v
```

- [ ] **Step 3: Implement the router**

Create `backend/app/domains/notifications/router.py`:

```python
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.notifications.schemas import (
    EnrollChannelIn, NotificationChannelOut, VapidPublicKeyOut,
)
from app.domains.notifications.service import enroll_channel, list_channels, remove_channel

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.post("/enroll", response_model=NotificationChannelOut)
async def enroll_route(
    req: EnrollChannelIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ch = await enroll_channel(db, current_user.id, kind=req.kind, token=req.token, platform=req.platform)
    return NotificationChannelOut.model_validate(ch)


@router.get("/channels", response_model=list[NotificationChannelOut])
async def list_channels_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return [NotificationChannelOut.model_validate(c) for c in await list_channels(db, current_user.id)]


@router.delete("/channels/{channel_id}")
async def delete_channel_route(
    channel_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not await remove_channel(db, current_user.id, channel_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Channel not found")
    return {"ok": True}


@router.get("/vapid-public-key", response_model=VapidPublicKeyOut)
async def vapid_public_key_route(current_user: User = Depends(get_current_user)):
    return VapidPublicKeyOut(public_key=settings.vapid_public_key)
```

Register in `backend/app/main.py`:

```python
from app.domains.notifications.router import router as notifications_router
# ... in the routers section:
app.include_router(notifications_router)
```

**Note:** verify `get_current_user` and `get_db` import paths by reading `backend/app/core/auth/dependencies.py` (or wherever the planner router imports them from) and matching. The exact module path may differ.

- [ ] **Step 4: Run + lint + commit**

```bash
cd backend && uv run pytest tests/domains/test_notifications_router.py tests/domains/test_gcal_scheduler.py -v
cd backend && uv run ruff check . && uv run ruff format .
git add backend/app/domains/notifications/router.py backend/app/main.py backend/tests/domains/test_notifications_router.py
git commit -m "feat(notifications): enroll + channels CRUD + vapid-public-key endpoints"
```

---

### Task 9: Frontend service worker + registration

**Files:**
- Create: `frontend/public/sw.js`
- Modify: `frontend/src/main.tsx`

- [ ] **Step 1: Create the service worker**

Create `frontend/public/sw.js`:

```javascript
/* Jarvis push service worker. Shows a notification on push, deep-links on click. */
self.addEventListener("install", (event) => { self.skipWaiting(); });
self.addEventListener("activate", (event) => { event.waitUntil(self.clients.claim()); });

self.addEventListener("push", (event) => {
  let data = { title: "Jarvis", body: "", url: "/" };
  try {
    if (event.data) data = { ...data, ...event.data.json() };
  } catch {
    if (event.data) data.body = event.data.text();
  }
  event.waitUntil(
    self.registration.showNotification(data.title, {
      body: data.body, data: { url: data.url || "/" },
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "/";
  event.waitUntil(
    (async () => {
      const all = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      for (const client of all) {
        if (client.url.includes(url) && "focus" in client) return client.focus();
      }
      if (self.clients.openWindow) return self.clients.openWindow(url);
    })()
  );
});
```

- [ ] **Step 2: Register in main.tsx**

Append to `frontend/src/main.tsx` (after the render call):

```ts
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch((err) => {
      console.warn("sw registration failed", err);
    });
  });
}
```

- [ ] **Step 3: Commit**

```bash
git add frontend/public/sw.js frontend/src/main.tsx
git commit -m "feat(notifications): service worker push + notificationclick handlers"
```

---

### Task 10: Frontend API client + types

**Files:**
- Create: `frontend/src/api/notifications.ts`
- Modify: `frontend/src/types/api.ts`

- [ ] **Step 1: Add types**

In `frontend/src/types/api.ts`:

```typescript
export interface NotificationChannel {
  id: string;
  kind: "web_push" | "fcm";
  platform: string | null;
  created_at: string;
}

export interface EnrollChannelBody {
  kind: "web_push" | "fcm";
  token: string;
  platform?: string;
}
```

- [ ] **Step 2: Create the client**

Create `frontend/src/api/notifications.ts`:

```typescript
import api from "./client";
import type { EnrollChannelBody, NotificationChannel } from "../types/api";

export async function enrollChannel(body: EnrollChannelBody): Promise<NotificationChannel> {
  const res = await api.post<NotificationChannel>("/notifications/enroll", body);
  return res.data;
}

export async function listChannels(): Promise<NotificationChannel[]> {
  const res = await api.get<NotificationChannel[]>("/notifications/channels");
  return res.data;
}

export async function removeChannel(id: string): Promise<void> {
  await api.delete(`/notifications/channels/${id}`);
}

export async function getVapidPublicKey(): Promise<{ public_key: string }> {
  const res = await api.get<{ public_key: string }>("/notifications/vapid-public-key");
  return res.data;
}
```

- [ ] **Step 3: Lint + commit**

```bash
cd frontend && npm run lint
git add frontend/src/api/notifications.ts frontend/src/types/api.ts
git commit -m "feat(notifications): frontend api client + types"
```

---

### Task 11: useWebPush hook + permission/subscription flow

**Files:**
- Create: `frontend/src/hooks/useWebPush.ts`
- Create: `frontend/src/__tests__/hooks/useWebPush.test.tsx`

**Behavior:** ask once, user-initiated (never on load). Flow: `Notification.requestPermission()` → on grant, `pushManager.subscribe({ userVisibleOnly: true, applicationServerKey })` → POST to `/enroll`.

- [ ] **Step 1: Implement the hook**

Create `frontend/src/hooks/useWebPush.ts`:

```typescript
import { useState } from "react";
import { enrollChannel, getVapidPublicKey } from "../api/notifications";

export type WebPushStatus = "idle" | "requesting" | "granted" | "denied" | "error";

function base64UrlToUint8Array(b64url: string): Uint8Array {
  const pad = "=".repeat((4 - (b64url.length % 4)) % 4);
  const b64 = (b64url + pad).replace(/-/g, "+").replace(/_/g, "/");
  const bin = atob(b64);
  const arr = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
  return arr;
}

export function useWebPush() {
  const [status, setStatus] = useState<WebPushStatus>("idle");

  async function enable(): Promise<void> {
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
      setStatus("error");
      return;
    }
    setStatus("requesting");
    try {
      const permission = await Notification.requestPermission();
      if (permission !== "granted") {
        setStatus("denied");
        return;
      }
      const { public_key } = await getVapidPublicKey();
      const reg = await navigator.serviceWorker.ready;
      const subscription = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: base64UrlToUint8Array(public_key),
      });
      await enrollChannel({
        kind: "web_push",
        token: JSON.stringify(subscription.toJSON()),
        platform: navigator.userAgent.includes("Mac") ? "chrome-mac" : navigator.platform,
      });
      setStatus("granted");
    } catch {
      setStatus("error");
    }
  }

  return { status, enable };
}
```

- [ ] **Step 2: Write the hook tests (mock PushManager)**

Create `frontend/src/__tests__/hooks/useWebPush.test.tsx`:

```tsx
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const subscribeMock = vi.fn();
const requestPermission = vi.fn();
vi.mock("../../api/notifications", () => ({
  enrollChannel: vi.fn().mockResolvedValue({ id: "c1" }),
  getVapidPublicKey: vi.fn().mockResolvedValue({ public_key: "BASE64URL_KEY" }),
}));

import { useWebPush } from "../../hooks/useWebPush";

function wrap(qc: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
}

beforeEach(() => {
  subscribeMock.mockResolvedValue({
    endpoint: "https://fcm/p/abc",
    keys: { p256dh: "p", auth: "a" },
    toJSON: () => ({ endpoint: "https://fcm/p/abc", keys: { p256dh: "p", auth: "a" } }),
  });
  requestPermission.mockResolvedValue("granted");
  Object.defineProperty(globalThis, "Notification", {
    configurable: true, value: { permission: "default", requestPermission },
  });
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: { ready: Promise.resolve({ pushManager: { subscribe: subscribeMock } }) },
  });
});

describe("useWebPush", () => {
  it("enrolls after the user grants permission", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { result } = renderHook(() => useWebPush(), { wrapper: wrap(qc) });
    await act(async () => { await result.current.enable(); });
    expect(requestPermission).toHaveBeenCalled();
    expect(subscribeMock).toHaveBeenCalled();
  });

  it("does not subscribe when permission is denied", async () => {
    requestPermission.mockResolvedValueOnce("denied");
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { result } = renderHook(() => useWebPush(), { wrapper: wrap(qc) });
    await act(async () => { await result.current.enable(); });
    expect(subscribeMock).not.toHaveBeenCalled();
    expect(result.current.status).toBe("denied");
  });
});
```

- [ ] **Step 3: Run + lint + commit**

```bash
cd frontend && npm run test -- --run src/__tests__/hooks/useWebPush.test.tsx
cd frontend && npm run lint
git add frontend/src/hooks/useWebPush.ts frontend/src/__tests__/hooks/useWebPush.test.tsx
git commit -m "feat(notifications): useWebPush hook with permission + subscribe + enroll"
```

---

### Task 12: Settings UI affordance (minimal)

**Files:**
- Create: `frontend/src/components/NotificationsPanel.tsx`
- Modify: `frontend/src/pages/Settings.tsx`

- [ ] **Step 1: Implement the panel**

Create `frontend/src/components/NotificationsPanel.tsx`:

```tsx
import { useQuery } from "@tanstack/react-query";
import { useWebPush } from "../hooks/useWebPush";
import { listChannels, removeChannel } from "../api/notifications";

export function NotificationsPanel() {
  const { status, enable } = useWebPush();
  const { data: channels = [], refetch } = useQuery({
    queryKey: ["notifications", "channels"],
    queryFn: listChannels,
  });

  const label =
    status === "granted" ? "Notifications enabled on this device"
    : status === "denied" ? "Permission denied in your browser"
    : status === "requesting" ? "Asking…"
    : "Enable notifications on this device";

  return (
    <section className="rounded-lg border border-border-default bg-bg-card p-4">
      <h2 className="font-serif text-lg text-text-primary mb-3">Notifications</h2>
      <button
        type="button"
        onClick={enable}
        disabled={status === "requesting" || status === "granted"}
        className="rounded bg-accent-gold px-3 py-1.5 text-sm text-black disabled:opacity-50"
      >
        {label}
      </button>
      {channels.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm text-text-secondary">
          {channels.map((c) => (
            <li key={c.id} className="flex items-center justify-between">
              <span>{c.platform || c.kind}</span>
              <button
                type="button"
                className="text-xs underline"
                onClick={async () => { await removeChannel(c.id); await refetch(); }}
              >
                remove
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

Wire into `frontend/src/pages/Settings.tsx` — add the import and render `<NotificationsPanel />` in the settings page.

- [ ] **Step 2: Lint + commit**

```bash
cd frontend && npm run lint
git add frontend/src/components/NotificationsPanel.tsx frontend/src/pages/Settings.tsx
git commit -m "feat(notifications): minimal enable/disable panel on settings page"
```

---

### Task 13: Android — Firebase Messaging service + token registration

> **Manual verification only — NOT CI-tested.** Requires a real device/emulator, Firebase project, and Firebase SDK jars on the build classpath. The Android app is hand-rolled (`javac`+`d8`, no Gradle).

**Files:**
- Modify: `mobile/android-wellbeing-app/build.sh`
- Modify: `mobile/android-wellbeing-app/AndroidManifest.xml`
- Create: `mobile/android-wellbeing-app/src/com/jarvis/wellbeing/JarvisMessagingService.java`
- Modify: `mobile/android-wellbeing-app/src/com/jarvis/wellbeing/MainActivity.java`

- [ ] **Step 1: Add Firebase jars to the build classpath**

Download from Maven Central the AARs for `firebase-messaging` and transitives (`firebase-common`, `firebase-iid`, `play-services-tasks`, `play-services-basement`), extract `classes.jar` into `mobile/android-wellbeing-app/libs/`. In `build.sh`, add the libs dir to the `javac` and `d8` classpaths. (Full build.sh changes in subagent output.)

> Manual verification: `cd mobile/android-wellbeing-app && ./build.sh` succeeds and produces `build/jarvis-wellbeing.apk`.

- [ ] **Step 2: Add POST_NOTIFICATIONS permission + service registration**

In `mobile/android-wellbeing-app/AndroidManifest.xml`:

```xml
<uses-permission android:name="android.permission.POST_NOTIFICATIONS" />
```

Inside `<application>`:

```xml
<service android:name=".JarvisMessagingService" android:exported="false">
    <intent-filter>
        <action android:name="com.google.firebase.MESSAGING_EVENT" />
    </intent-filter>
</service>
<meta-data
    android:name="com.google.firebase.messaging.default_notification_channel_id"
    android:value="jarvis_alerts" />
```

- [ ] **Step 3: Implement `JarvisMessagingService.java`**

Create `mobile/android-wellbeing-app/src/com/jarvis/wellbeing/JarvisMessagingService.java` — extends `FirebaseMessagingService`, receives `RemoteMessage`s, builds a `Notification` via `NotificationManager`, wires a `PendingIntent` to open the app at the `url` data field. (Full Java code in subagent output. If `androidx.core.app.NotificationCompat` isn't on the classpath, fall back to `android.app.Notification.Builder` (API 26+, the project's min-sdk).)

- [ ] **Step 4: Register FCM token on app start**

In `MainActivity.java`, after pairing success, call `FirebaseMessaging.getInstance().getToken()` and POST to `/api/notifications/enroll` with `kind="fcm"`. (Full helper in subagent output.)

> **Known integration risk:** the wellbeing app authenticates with a wellbeing-domain device token, which may not be a user JWT that `get_current_user` accepts. If the enroll POST 401s during manual verification, that's the integration gap to close (have pairing mint a user-scoped JWT, or accept the device token at `/enroll`).

- [ ] **Step 5: Manual end-to-end verification**

Build + sideload, pair, grant POST_NOTIFICATIONS, confirm an `fcm` row appears in `GET /api/notifications/channels`. Then `send_now(...)` from the backend and confirm a system notification appears; tap → opens at the deep-link.

- [ ] **Step 6: Commit**

```bash
git add mobile/android-wellbeing-app/build.sh mobile/android-wellbeing-app/AndroidManifest.xml mobile/android-wellbeing-app/src/com/jarvis/wellbeing/JarvisMessagingService.java mobile/android-wellbeing-app/src/com/jarvis/wellbeing/MainActivity.java
git commit -m "feat(notifications): android FCM service + token registration (manual verification)"
```

---

### Task 14: Final verification + lint gates

- [ ] **Step 1: Backend full notifications suite**

```bash
cd backend && uv run pytest tests/domains/test_notifications_service.py tests/domains/test_notifications_channels.py tests/domains/test_notifications_dispatch.py tests/domains/test_notifications_router.py tests/domains/test_gcal_scheduler.py -v
```

- [ ] **Step 2: Frontend full suite**

```bash
cd frontend && npm run test -- --run
```

- [ ] **Step 3: Lint gates**

```bash
cd backend && uv run ruff check . && uv run ruff format --check .
cd frontend && npm run lint
```

- [ ] **Step 4: Full regression sweep**

```bash
cd backend && uv run pytest -q
```

- [ ] **Step 5: Manual smoke (operator, local)**

```bash
cd backend && uv run uvicorn app.main:app --reload
```

Open Settings → "Enable notifications on this device", grant permission, confirm a `web_push` row in channels. Exercise AC4 (upsert on same kind+ref_id), AC5 (cancel_by_ref), AC6 (410 cleanup), AC7 (restart survival).

- [ ] **Step 6: Final commit**

```bash
git add -A && git commit -m "feat: notifications foundation (web push + fcm + dispatch)"
```

---

## Notes for the implementer

- **`register_jobs()` is called in tests; the dispatch job must register idempotently** (`replace_existing=True`) — mirrors `gcal_ping`.
- **`firebase-admin` is initialised lazily and once** in `fcm.py`; tests patch `fcm.messaging` so the real SDK is never touched in CI.
- **`pywebpush` is patched at `web_push.webpush`** in tests — real VAPID keys never required for CI.
- **The Android slice has no automated tests by design** (no emulator in CI, no Gradle). Verify by hand.
- **Verify the auth dependency path.** Read `backend/app/domains/planner/router.py` to see exactly how `get_current_user` and `get_db` are imported, and match that in the notifications router.
- **The wellbeing device token may not be a user JWT.** If the Android enroll POST 401s during manual verification, that's the integration gap to close.
