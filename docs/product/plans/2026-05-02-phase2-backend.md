# Phase 2 Backend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement all backend endpoints, AI extraction pipeline, suggestions system, Today narration, weekly summaries, user settings, and rail widgets for Phase 2 MVP.

**Architecture:** Four new domains (journal, suggestions, weekly_summaries, settings), a widgets module, and an expanded AI layer with 5 prompt types. Extraction writes to a staging `suggestions` table; approval materializes into domain tables. The old `core/review/` module is replaced by `suggestions`.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy (async, SQLite), Alembic, LiteLLM, Pydantic v2, pytest + httpx

---

## File Structure

### New files

```
backend/app/
├── ai/
│   ├── prompts.py              # prompt templates for triage, extract, reparse, narration, weekly_summary
│   └── narration.py            # Today narration + weekly summary generation services
├── domains/
│   ├── journal/
│   │   ├── __init__.py
│   │   ├── router.py           # PUT /{date}, POST /{date}/extract, GET /{date}, GET /recent
│   │   ├── service.py          # upsert_entry, get_entry, list_recent, trigger_extraction
│   │   └── schemas.py          # JournalSave, JournalResponse, ExtractResponse
│   ├── suggestions/
│   │   ├── __init__.py
│   │   ├── models.py           # Suggestion SQLAlchemy model
│   │   ├── router.py           # GET, GET /count, PATCH /{id}, POST /{id}/approve, POST /{id}/dismiss, POST /bulk
│   │   ├── service.py          # list_pending, get, create, update, approve (materialize), dismiss, bulk_action
│   │   └── schemas.py          # SuggestionResponse, SuggestionEdit, BulkAction
│   ├── weekly_summaries/
│   │   ├── __init__.py
│   │   ├── models.py           # WeeklySummary SQLAlchemy model
│   │   ├── router.py           # GET ?week=, GET /latest, POST /generate
│   │   ├── service.py          # generate, get_by_week, get_latest
│   │   └── schemas.py          # WeeklySummaryResponse
│   └── settings/
│       ├── __init__.py
│       ├── models.py           # UserSettings SQLAlchemy model
│       ├── router.py           # GET, PATCH
│       ├── service.py          # get_or_create, update
│       └── schemas.py          # UserSettingsResponse, UserSettingsUpdate
├── widgets/
│   ├── __init__.py
│   ├── router.py               # registers all GET /api/widgets/* routes
│   ├── yesterday.py
│   ├── open_loops.py
│   ├── patterns.py
│   ├── body_today.py
│   ├── open_goals.py
│   ├── momentum.py
│   ├── streak.py
│   ├── week_question.py
│   ├── related_entry.py
│   └── jarvis_memory.py
backend/tests/
├── domains/
│   ├── test_journal.py
│   ├── test_suggestions.py
│   ├── test_weekly_summaries.py
│   └── test_settings.py
├── test_extraction.py
├── test_narration.py
└── test_widgets.py
```

### Modified files

```
backend/app/main.py             # register new routers, remove review router
backend/app/ai/schemas.py       # add TriageResult, NarrationResult, WeeklySummaryResult schemas
backend/app/ai/extraction.py    # implement the ExtractionEngine (replace stub)
backend/tests/conftest.py       # add new model imports for table creation
backend/alembic/env.py          # add new model imports
```

### Removed files

```
backend/app/core/review/router.py
backend/app/core/review/service.py
backend/tests/test_review.py
```

---

## Task 1: Database migration — suggestions, weekly_summaries, user_settings tables

**Files:**
- Create: `backend/app/domains/suggestions/models.py`
- Create: `backend/app/domains/suggestions/__init__.py`
- Create: `backend/app/domains/weekly_summaries/models.py`
- Create: `backend/app/domains/weekly_summaries/__init__.py`
- Create: `backend/app/domains/settings/models.py`
- Create: `backend/app/domains/settings/__init__.py`
- Modify: `backend/tests/conftest.py`
- Modify: `backend/alembic/env.py`

- [ ] **Step 1: Create Suggestion model**

Create `backend/app/domains/suggestions/__init__.py` (empty file).

Create `backend/app/domains/suggestions/models.py`:

```python
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class Suggestion(Base):
    __tablename__ = "suggestions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    input_source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    parsed_data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    goal_id: Mapped[str | None] = mapped_column(ForeignKey("goals.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
```

- [ ] **Step 2: Create WeeklySummary model**

Create `backend/app/domains/weekly_summaries/__init__.py` (empty file).

Create `backend/app/domains/weekly_summaries/models.py`:

```python
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class WeeklySummary(Base):
    __tablename__ = "weekly_summaries"
    __table_args__ = (UniqueConstraint("user_id", "week_start", name="uq_user_week"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    week_start: Mapped[date] = mapped_column(Date, nullable=False)
    narrative: Mapped[str] = mapped_column(Text, nullable=False)
    patterns: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    wins: Mapped[list | None] = mapped_column(JSON, nullable=True)
    promises: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    reflection_question: Mapped[str] = mapped_column(Text, nullable=False)
    push_level_used: Mapped[int] = mapped_column(Integer, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
```

- [ ] **Step 3: Create UserSettings model**

Create `backend/app/domains/settings/__init__.py` (empty file).

Create `backend/app/domains/settings/models.py`:

```python
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class UserSettings(Base):
    __tablename__ = "user_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), unique=True, nullable=False)
    push_level: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    enabled_widgets: Mapped[list] = mapped_column(JSON, nullable=False, default=lambda: ["yesterday", "open_loops", "body_today", "week_question"])
    rail_collapsed_by_page: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
```

- [ ] **Step 4: Update conftest.py and alembic env.py with new model imports**

Add these imports to `backend/tests/conftest.py` (after the existing model imports, before `from app.core.db import get_db`):

```python
import app.domains.suggestions.models  # noqa: F401
import app.domains.weekly_summaries.models  # noqa: F401
import app.domains.settings.models  # noqa: F401
```

Add the same three imports to `backend/alembic/env.py` (after the existing model imports):

```python
import app.domains.suggestions.models  # noqa: F401
import app.domains.weekly_summaries.models  # noqa: F401
import app.domains.settings.models  # noqa: F401
```

- [ ] **Step 5: Verify tables are created in tests**

Run: `cd backend && python -m pytest tests/test_health.py -v`

Expected: PASS — the `setup_db` fixture runs `Base.metadata.create_all` which now includes the three new tables. If this passes, the models are correctly registered.

- [ ] **Step 6: Generate Alembic migration**

Run: `cd backend && alembic revision --autogenerate -m "add suggestions, weekly_summaries, user_settings tables"`

Verify the generated migration creates `suggestions`, `weekly_summaries`, and `user_settings` tables with all expected columns. Do not modify existing tables.

- [ ] **Step 7: Run migration**

Run: `cd backend && alembic upgrade head`

Expected: Migration applies cleanly.

- [ ] **Step 8: Commit**

```bash
git add backend/app/domains/suggestions/ backend/app/domains/weekly_summaries/ backend/app/domains/settings/ backend/tests/conftest.py backend/alembic/env.py backend/alembic/versions/
git commit -m "feat: add suggestions, weekly_summaries, user_settings tables"
```

---

## Task 2: User settings domain — CRUD endpoints

**Files:**
- Create: `backend/app/domains/settings/schemas.py`
- Create: `backend/app/domains/settings/service.py`
- Create: `backend/app/domains/settings/router.py`
- Create: `backend/tests/domains/test_settings.py`
- Modify: `backend/app/main.py`

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/domains/test_settings.py`:

```python
import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_get_settings_creates_defaults(client, auth_headers):
    res = await client.get("/api/settings", headers=auth_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["push_level"] == 3
    assert isinstance(data["enabled_widgets"], list)
    assert "yesterday" in data["enabled_widgets"]
    assert isinstance(data["rail_collapsed_by_page"], dict)


async def test_get_settings_idempotent(client, auth_headers):
    res1 = await client.get("/api/settings", headers=auth_headers)
    res2 = await client.get("/api/settings", headers=auth_headers)
    assert res1.json()["id"] == res2.json()["id"]


async def test_update_push_level(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"push_level": 5},
    )
    assert res.status_code == 200
    assert res.json()["push_level"] == 5


async def test_update_enabled_widgets(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"enabled_widgets": ["patterns", "momentum"]},
    )
    assert res.status_code == 200
    assert res.json()["enabled_widgets"] == ["patterns", "momentum"]


async def test_update_rail_collapsed(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"rail_collapsed_by_page": {"today": True, "journal": False}},
    )
    assert res.status_code == 200
    assert res.json()["rail_collapsed_by_page"]["today"] is True


async def test_partial_update_preserves_other_fields(client, auth_headers):
    await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"push_level": 1},
    )
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"enabled_widgets": ["patterns"]},
    )
    assert res.json()["push_level"] == 1
    assert res.json()["enabled_widgets"] == ["patterns"]


async def test_push_level_validation(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"push_level": 6},
    )
    assert res.status_code == 422


async def test_settings_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "u1@example.com", "password": "secret", "name": "U1"},
    )
    r2 = await client.post(
        "/api/auth/register",
        json={"email": "u2@example.com", "password": "secret", "name": "U2"},
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}

    await client.patch("/api/settings", headers=h1, json={"push_level": 1})
    await client.patch("/api/settings", headers=h2, json={"push_level": 5})

    s1 = await client.get("/api/settings", headers=h1)
    s2 = await client.get("/api/settings", headers=h2)
    assert s1.json()["push_level"] == 1
    assert s2.json()["push_level"] == 5
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/domains/test_settings.py -v`

Expected: FAIL — router not registered yet.

- [ ] **Step 3: Create schemas**

Create `backend/app/domains/settings/schemas.py`:

```python
from pydantic import BaseModel, Field


class UserSettingsResponse(BaseModel):
    id: str
    push_level: int
    enabled_widgets: list[str]
    rail_collapsed_by_page: dict

    model_config = {"from_attributes": True}


class UserSettingsUpdate(BaseModel):
    push_level: int | None = Field(default=None, ge=1, le=5)
    enabled_widgets: list[str] | None = None
    rail_collapsed_by_page: dict | None = None
```

- [ ] **Step 4: Create service**

Create `backend/app/domains/settings/service.py`:

```python
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.settings.models import UserSettings


async def get_or_create(db: AsyncSession, user_id: str) -> UserSettings:
    result = await db.execute(
        select(UserSettings).where(UserSettings.user_id == user_id)
    )
    settings = result.scalar_one_or_none()
    if settings is None:
        settings = UserSettings(user_id=user_id)
        db.add(settings)
        await db.flush()
    return settings


async def update_settings(db: AsyncSession, settings: UserSettings, data: dict) -> UserSettings:
    for key, value in data.items():
        setattr(settings, key, value)
    await db.flush()
    await db.refresh(settings)
    return settings
```

- [ ] **Step 5: Create router**

Create `backend/app/domains/settings/router.py`:

```python
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.settings.schemas import UserSettingsResponse, UserSettingsUpdate
from app.domains.settings.service import get_or_create, update_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("", response_model=UserSettingsResponse)
async def get_settings_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    settings = await get_or_create(db, current_user.id)
    return UserSettingsResponse.model_validate(settings)


@router.patch("", response_model=UserSettingsResponse)
async def update_settings_route(
    req: UserSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    settings = await get_or_create(db, current_user.id)
    updated = await update_settings(db, settings, req.model_dump(exclude_unset=True))
    return UserSettingsResponse.model_validate(updated)
```

- [ ] **Step 6: Register router in main.py**

Add to `backend/app/main.py` imports:

```python
from app.domains.settings.router import router as settings_router
```

Add to router registrations:

```python
app.include_router(settings_router)
```

- [ ] **Step 7: Run tests**

Run: `cd backend && python -m pytest tests/domains/test_settings.py -v`

Expected: All 8 tests PASS.

- [ ] **Step 8: Commit**

```bash
git add backend/app/domains/settings/ backend/tests/domains/test_settings.py backend/app/main.py
git commit -m "feat: add user settings domain — push_level, widgets, rail state"
```

---

## Task 3: Journal domain — autosave and retrieval endpoints

**Files:**
- Create: `backend/app/domains/journal/__init__.py`
- Create: `backend/app/domains/journal/schemas.py`
- Create: `backend/app/domains/journal/service.py`
- Create: `backend/app/domains/journal/router.py`
- Create: `backend/tests/domains/test_journal.py`
- Modify: `backend/app/main.py`

- [ ] **Step 1: Write the failing tests**

Create `backend/app/domains/journal/__init__.py` (empty file).

Create `backend/tests/domains/test_journal.py`:

```python
import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_save_creates_entry(client, auth_headers):
    res = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Had a good day today."},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["input_source_id"] is not None
    assert data["saved_at"] is not None


async def test_save_upserts_same_date(client, auth_headers):
    r1 = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "First draft."},
    )
    r2 = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Updated draft."},
    )
    assert r1.json()["input_source_id"] == r2.json()["input_source_id"]


async def test_get_entry(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Today was productive."},
    )
    res = await client.get("/api/journal/2026-05-01", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["text"] == "Today was productive."
    assert res.json()["date"] == "2026-05-01"
    assert res.json()["extraction_status"] == "pending"


async def test_get_entry_not_found(client, auth_headers):
    res = await client.get("/api/journal/2026-01-01", headers=auth_headers)
    assert res.status_code == 404


async def test_list_recent(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Day 1"},
    )
    await client.put(
        "/api/journal/2026-05-02",
        headers=auth_headers,
        json={"text": "Day 2"},
    )
    await client.put(
        "/api/journal/2026-05-03",
        headers=auth_headers,
        json={"text": "Day 3"},
    )
    res = await client.get("/api/journal/recent?days=2", headers=auth_headers)
    assert res.status_code == 200
    entries = res.json()
    assert len(entries) == 2
    assert entries[0]["date"] == "2026-05-03"
    assert entries[1]["date"] == "2026-05-02"


async def test_journal_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "u1@example.com", "password": "secret", "name": "U1"},
    )
    r2 = await client.post(
        "/api/auth/register",
        json={"email": "u2@example.com", "password": "secret", "name": "U2"},
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}

    await client.put("/api/journal/2026-05-01", headers=h1, json={"text": "U1 journal"})
    await client.put("/api/journal/2026-05-01", headers=h2, json={"text": "U2 journal"})

    e1 = await client.get("/api/journal/2026-05-01", headers=h1)
    e2 = await client.get("/api/journal/2026-05-01", headers=h2)
    assert e1.json()["text"] == "U1 journal"
    assert e2.json()["text"] == "U2 journal"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/domains/test_journal.py -v`

Expected: FAIL — router not registered.

- [ ] **Step 3: Create schemas**

Create `backend/app/domains/journal/schemas.py`:

```python
from datetime import date, datetime

from pydantic import BaseModel


class JournalSave(BaseModel):
    text: str


class JournalSaveResponse(BaseModel):
    input_source_id: str
    saved_at: datetime


class JournalEntryResponse(BaseModel):
    input_source_id: str
    text: str
    date: date
    extraction_status: str
    saved_at: datetime
```

- [ ] **Step 4: Create service**

Create `backend/app/domains/journal/service.py`:

```python
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import InputSource


async def upsert_entry(db: AsyncSession, user_id: str, entry_date: date, text: str) -> InputSource:
    result = await db.execute(
        select(InputSource).where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date == entry_date,
        )
    )
    entry = result.scalar_one_or_none()
    if entry is None:
        entry = InputSource(user_id=user_id, type="journal", content=text, date=entry_date)
        db.add(entry)
    else:
        entry.content = text
    await db.flush()
    await db.refresh(entry)
    return entry


async def get_entry(db: AsyncSession, user_id: str, entry_date: date) -> InputSource | None:
    result = await db.execute(
        select(InputSource).where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date == entry_date,
        )
    )
    return result.scalar_one_or_none()


async def list_recent(db: AsyncSession, user_id: str, days: int = 7) -> list[InputSource]:
    cutoff = date.today() - timedelta(days=days)
    result = await db.execute(
        select(InputSource)
        .where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date > cutoff,
        )
        .order_by(InputSource.date.desc())
    )
    return list(result.scalars().all())
```

- [ ] **Step 5: Create router**

Create `backend/app/domains/journal/router.py`:

```python
from datetime import date as Date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.journal.schemas import JournalEntryResponse, JournalSave, JournalSaveResponse
from app.domains.journal.service import get_entry, list_recent, upsert_entry

router = APIRouter(prefix="/api/journal", tags=["journal"])


@router.put("/{entry_date}", response_model=JournalSaveResponse)
async def save_entry_route(
    entry_date: Date,
    req: JournalSave,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    entry = await upsert_entry(db, current_user.id, entry_date, req.text)
    return JournalSaveResponse(input_source_id=entry.id, saved_at=entry.updated_at)


@router.get("/recent", response_model=list[JournalEntryResponse])
async def list_recent_route(
    days: int = Query(default=7, ge=1, le=90),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    entries = await list_recent(db, current_user.id, days)
    return [
        JournalEntryResponse(
            input_source_id=e.id,
            text=e.content,
            date=e.date,
            extraction_status=e.extraction_status,
            saved_at=e.updated_at,
        )
        for e in entries
    ]


@router.get("/{entry_date}", response_model=JournalEntryResponse)
async def get_entry_route(
    entry_date: Date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    entry = await get_entry(db, current_user.id, entry_date)
    if not entry:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entry not found")
    return JournalEntryResponse(
        input_source_id=entry.id,
        text=entry.content,
        date=entry.date,
        extraction_status=entry.extraction_status,
        saved_at=entry.updated_at,
    )
```

Note: `/recent` is defined before `/{entry_date}` so FastAPI matches it first.

- [ ] **Step 6: Register router in main.py**

Add to `backend/app/main.py` imports:

```python
from app.domains.journal.router import router as journal_router
```

Add to router registrations:

```python
app.include_router(journal_router)
```

- [ ] **Step 7: Run tests**

Run: `cd backend && python -m pytest tests/domains/test_journal.py -v`

Expected: All 7 tests PASS.

- [ ] **Step 8: Commit**

```bash
git add backend/app/domains/journal/ backend/tests/domains/test_journal.py backend/app/main.py
git commit -m "feat: add journal domain — autosave, retrieval, recent entries"
```

---

## Task 4: Suggestions domain — CRUD and bell endpoints (no materialization yet)

**Files:**
- Create: `backend/app/domains/suggestions/schemas.py`
- Create: `backend/app/domains/suggestions/service.py`
- Create: `backend/app/domains/suggestions/router.py`
- Create: `backend/tests/domains/test_suggestions.py`
- Modify: `backend/app/main.py`

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/domains/test_suggestions.py`:

```python
import pytest

from app.domains.suggestions.models import Suggestion


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


@pytest.fixture
async def seed_suggestions(auth_and_user, db):
    headers, user_id = auth_and_user
    s1 = Suggestion(
        user_id=user_id,
        type="task",
        body_text="Call amma at 9pm",
        parsed_data={"priority": 3},
        status="pending",
    )
    s2 = Suggestion(
        user_id=user_id,
        type="workout",
        body_text="Went for a 5k run",
        parsed_data={"log_type": "workout", "exercise_name": "running", "duration_minutes": 30},
        status="pending",
    )
    s3 = Suggestion(
        user_id=user_id,
        type="task",
        body_text="Old dismissed task",
        parsed_data={},
        status="dismissed",
    )
    db.add_all([s1, s2, s3])
    await db.flush()
    return headers, user_id, s1, s2, s3


async def test_list_pending(client, seed_suggestions):
    headers, _, _, _, _ = seed_suggestions
    res = await client.get("/api/suggestions", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 2
    assert data[0]["body_text"] in ("Call amma at 9pm", "Went for a 5k run")


async def test_count(client, seed_suggestions):
    headers, _, _, _, _ = seed_suggestions
    res = await client.get("/api/suggestions/count", headers=headers)
    assert res.status_code == 200
    assert res.json()["count"] == 2


async def test_dismiss(client, seed_suggestions):
    headers, _, s1, _, _ = seed_suggestions
    res = await client.post(f"/api/suggestions/{s1.id}/dismiss", headers=headers)
    assert res.status_code == 200
    assert res.json()["dismissed"] is True
    count = await client.get("/api/suggestions/count", headers=headers)
    assert count.json()["count"] == 1


async def test_bulk_action(client, seed_suggestions):
    headers, _, s1, s2, _ = seed_suggestions
    res = await client.post(
        "/api/suggestions/bulk",
        headers=headers,
        json={"actions": [
            {"id": s1.id, "action": "dismiss"},
            {"id": s2.id, "action": "dismiss"},
        ]},
    )
    assert res.status_code == 200
    assert res.json()["processed"] == 2
    count = await client.get("/api/suggestions/count", headers=headers)
    assert count.json()["count"] == 0


async def test_update_body_text(client, seed_suggestions):
    headers, _, s1, _, _ = seed_suggestions
    res = await client.patch(
        f"/api/suggestions/{s1.id}",
        headers=headers,
        json={"body_text": "Call amma at 8pm instead"},
    )
    assert res.status_code == 200
    assert res.json()["body_text"] == "Call amma at 8pm instead"


async def test_suggestions_user_scoped(client, db):
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "u1@example.com", "password": "secret", "name": "U1"},
    )
    r2 = await client.post(
        "/api/auth/register",
        json={"email": "u2@example.com", "password": "secret", "name": "U2"},
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    u1_id = r1.json()["user"]["id"]

    db.add(Suggestion(user_id=u1_id, type="task", body_text="U1 task", parsed_data={}, status="pending"))
    await db.flush()

    c1 = await client.get("/api/suggestions/count", headers=h1)
    c2 = await client.get("/api/suggestions/count", headers=h2)
    assert c1.json()["count"] == 1
    assert c2.json()["count"] == 0
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/domains/test_suggestions.py -v`

Expected: FAIL — router not registered.

- [ ] **Step 3: Create schemas**

Create `backend/app/domains/suggestions/schemas.py`:

```python
from datetime import datetime

from pydantic import BaseModel


class SuggestionResponse(BaseModel):
    id: str
    type: str
    body_text: str
    parsed_data: dict
    goal_id: str | None = None
    goal_name: str | None = None
    input_source_id: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class SuggestionEdit(BaseModel):
    body_text: str


class BulkActionItem(BaseModel):
    id: str
    action: str  # "approve" or "dismiss"


class BulkActionRequest(BaseModel):
    actions: list[BulkActionItem]
```

- [ ] **Step 4: Create service**

Create `backend/app/domains/suggestions/service.py`:

```python
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.suggestions.models import Suggestion


async def list_pending(db: AsyncSession, user_id: str) -> list[Suggestion]:
    result = await db.execute(
        select(Suggestion)
        .where(Suggestion.user_id == user_id, Suggestion.status == "pending")
        .order_by(Suggestion.created_at.desc())
    )
    return list(result.scalars().all())


async def count_pending(db: AsyncSession, user_id: str) -> int:
    suggestions = await list_pending(db, user_id)
    return len(suggestions)


async def get_suggestion(db: AsyncSession, user_id: str, suggestion_id: str) -> Suggestion | None:
    result = await db.execute(
        select(Suggestion).where(Suggestion.id == suggestion_id, Suggestion.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def create_suggestion(db: AsyncSession, user_id: str, data: dict) -> Suggestion:
    suggestion = Suggestion(user_id=user_id, **data)
    db.add(suggestion)
    await db.flush()
    return suggestion


async def update_suggestion(db: AsyncSession, suggestion: Suggestion, data: dict) -> Suggestion:
    for key, value in data.items():
        setattr(suggestion, key, value)
    await db.flush()
    await db.refresh(suggestion)
    return suggestion


async def dismiss_suggestion(db: AsyncSession, suggestion: Suggestion) -> None:
    suggestion.status = "dismissed"
    suggestion.resolved_at = datetime.now(UTC)
    await db.flush()


async def dismiss_by_input_source(db: AsyncSession, user_id: str, input_source_id: str) -> int:
    result = await db.execute(
        select(Suggestion).where(
            Suggestion.user_id == user_id,
            Suggestion.input_source_id == input_source_id,
            Suggestion.status == "pending",
        )
    )
    suggestions = list(result.scalars().all())
    for s in suggestions:
        s.status = "dismissed"
        s.resolved_at = datetime.now(UTC)
    await db.flush()
    return len(suggestions)


async def bulk_action(db: AsyncSession, user_id: str, actions: list[dict]) -> int:
    processed = 0
    for action_data in actions:
        suggestion = await get_suggestion(db, user_id, action_data["id"])
        if not suggestion or suggestion.status != "pending":
            continue
        if action_data["action"] == "dismiss":
            await dismiss_suggestion(db, suggestion)
            processed += 1
        elif action_data["action"] == "approve":
            suggestion.status = "approved"
            suggestion.resolved_at = datetime.now(UTC)
            await db.flush()
            processed += 1
    return processed
```

- [ ] **Step 5: Create router**

Create `backend/app/domains/suggestions/router.py`:

```python
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.suggestions.schemas import (
    BulkActionRequest,
    SuggestionEdit,
    SuggestionResponse,
)
from app.domains.suggestions.service import (
    bulk_action,
    count_pending,
    dismiss_suggestion,
    get_suggestion,
    list_pending,
    update_suggestion,
)

router = APIRouter(prefix="/api/suggestions", tags=["suggestions"])


@router.get("", response_model=list[SuggestionResponse])
async def list_suggestions_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    suggestions = await list_pending(db, current_user.id)
    return [SuggestionResponse.model_validate(s) for s in suggestions]


@router.get("/count")
async def count_suggestions_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    count = await count_pending(db, current_user.id)
    return {"count": count}


@router.patch("/{suggestion_id}", response_model=SuggestionResponse)
async def update_suggestion_route(
    suggestion_id: str,
    req: SuggestionEdit,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    suggestion = await get_suggestion(db, current_user.id, suggestion_id)
    if not suggestion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suggestion not found")
    updated = await update_suggestion(db, suggestion, req.model_dump(exclude_unset=True))
    return SuggestionResponse.model_validate(updated)


@router.post("/{suggestion_id}/dismiss")
async def dismiss_suggestion_route(
    suggestion_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    suggestion = await get_suggestion(db, current_user.id, suggestion_id)
    if not suggestion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suggestion not found")
    await dismiss_suggestion(db, suggestion)
    return {"dismissed": True}


@router.post("/bulk")
async def bulk_action_route(
    req: BulkActionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    actions_dicts = [a.model_dump() for a in req.actions]
    processed = await bulk_action(db, current_user.id, actions_dicts)
    return {"processed": processed}
```

- [ ] **Step 6: Register router in main.py**

Add to `backend/app/main.py` imports:

```python
from app.domains.suggestions.router import router as suggestions_router
```

Add to router registrations:

```python
app.include_router(suggestions_router)
```

- [ ] **Step 7: Run tests**

Run: `cd backend && python -m pytest tests/domains/test_suggestions.py -v`

Expected: All 7 tests PASS.

- [ ] **Step 8: Commit**

```bash
git add backend/app/domains/suggestions/schemas.py backend/app/domains/suggestions/service.py backend/app/domains/suggestions/router.py backend/tests/domains/test_suggestions.py backend/app/main.py
git commit -m "feat: add suggestions domain — list, count, dismiss, bulk, edit"
```

---

## Task 5: Suggestion approval — materialize into domain tables

**Files:**
- Modify: `backend/app/domains/suggestions/service.py`
- Modify: `backend/app/domains/suggestions/router.py`
- Modify: `backend/tests/domains/test_suggestions.py`

- [ ] **Step 1: Write the failing tests**

Add to `backend/tests/domains/test_suggestions.py`:

```python
async def test_approve_task_creates_task_record(client, seed_suggestions, db):
    headers, user_id, s1, _, _ = seed_suggestions
    res = await client.post(f"/api/suggestions/{s1.id}/approve", headers=headers)
    assert res.status_code == 200
    assert res.json()["approved"] is True
    assert res.json()["created_record"]["table"] == "tasks"
    assert res.json()["created_record"]["id"] is not None

    # Verify task actually created
    tasks = await client.get("/api/tasks?status=confirmed", headers=headers)
    assert len(tasks.json()) == 1
    assert tasks.json()[0]["title"] == "Call amma at 9pm"


async def test_approve_workout_creates_fitness_record(client, seed_suggestions, db):
    headers, _, _, s2, _ = seed_suggestions
    res = await client.post(f"/api/suggestions/{s2.id}/approve", headers=headers)
    assert res.status_code == 200
    assert res.json()["created_record"]["table"] == "fitness"


async def test_approve_sets_status(client, seed_suggestions):
    headers, _, s1, _, _ = seed_suggestions
    await client.post(f"/api/suggestions/{s1.id}/approve", headers=headers)
    count = await client.get("/api/suggestions/count", headers=headers)
    assert count.json()["count"] == 1  # only s2 remaining


async def test_approve_with_goal_link(client, seed_suggestions, db):
    headers, user_id, s1, _, _ = seed_suggestions
    # Create a goal first
    goal_res = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Family", "category": "personal"},
    )
    goal_id = goal_res.json()["id"]
    # Update suggestion to have goal_id
    s1.goal_id = goal_id
    await db.flush()

    res = await client.post(f"/api/suggestions/{s1.id}/approve", headers=headers)
    assert res.status_code == 200

    tasks = await client.get("/api/tasks?status=confirmed", headers=headers)
    assert tasks.json()[0]["goal_id"] == goal_id
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/domains/test_suggestions.py::test_approve_task_creates_task_record -v`

Expected: FAIL — no `/approve` route.

- [ ] **Step 3: Add materialization logic to service**

Add to `backend/app/domains/suggestions/service.py`:

```python
from datetime import date

from app.domains.tasks.models import Task
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.nutrition.models import NutritionLog
from app.domains.sleep.models import SleepLog
from app.domains.mental.models import MentalFitnessLog
from app.domains.events.models import GenericEvent


MATERIALIZE_MAP = {
    "task": ("tasks", _materialize_task),
    "workout": ("fitness", _materialize_fitness),
    "meal": ("nutrition", _materialize_nutrition),
    "sleep": ("sleep", _materialize_sleep),
    "mood": ("mental", _materialize_mental),
    "mental": ("mental", _materialize_mental),
    "event": ("events", _materialize_event),
}
```

Since Python requires functions to be defined before referencing them, implement the full addition to `backend/app/domains/suggestions/service.py` by adding these functions before `MATERIALIZE_MAP` and updating the imports:

Add to the top-level imports:

```python
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.events.models import GenericEvent
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.mental.models import MentalFitnessLog
from app.domains.nutrition.models import NutritionLog
from app.domains.sleep.models import SleepLog
from app.domains.suggestions.models import Suggestion
from app.domains.tasks.models import Task
```

Add these functions after the existing `bulk_action` function:

```python
def _materialize_task(db: AsyncSession, user_id: str, suggestion: Suggestion) -> Task:
    parsed = suggestion.parsed_data
    task = Task(
        user_id=user_id,
        source_id=suggestion.input_source_id,
        goal_id=suggestion.goal_id,
        title=suggestion.body_text,
        description=parsed.get("description"),
        priority=parsed.get("priority", 3),
        status="confirmed",
        due_date=parsed.get("due_date"),
        ai_reasoning=parsed.get("ai_reasoning"),
    )
    db.add(task)
    return task


def _materialize_fitness(db: AsyncSession, user_id: str, suggestion: Suggestion) -> PhysicalFitnessLog:
    parsed = suggestion.parsed_data
    record = PhysicalFitnessLog(
        user_id=user_id,
        source_id=suggestion.input_source_id,
        date=date.today(),
        log_type=parsed.get("log_type", "workout"),
        exercise_name=parsed.get("exercise_name"),
        duration_minutes=parsed.get("duration_minutes"),
        value=parsed.get("value"),
        unit=parsed.get("unit"),
        is_pr=parsed.get("is_pr", False),
        body_weight_kg=parsed.get("body_weight_kg"),
        notes=parsed.get("notes"),
        status="confirmed",
    )
    db.add(record)
    return record


def _materialize_nutrition(db: AsyncSession, user_id: str, suggestion: Suggestion) -> NutritionLog:
    parsed = suggestion.parsed_data
    record = NutritionLog(
        user_id=user_id,
        source_id=suggestion.input_source_id,
        date=date.today(),
        meal_type=parsed.get("meal_type", "meal"),
        description=suggestion.body_text,
        calories=parsed.get("calories"),
        water_ml=parsed.get("water_ml"),
        is_cheat_meal=parsed.get("is_cheat_meal", False),
        notes=parsed.get("notes"),
        status="confirmed",
    )
    db.add(record)
    return record


def _materialize_sleep(db: AsyncSession, user_id: str, suggestion: Suggestion) -> SleepLog:
    parsed = suggestion.parsed_data
    record = SleepLog(
        user_id=user_id,
        source_id=suggestion.input_source_id,
        date=date.today(),
        bed_time=parsed.get("bed_time"),
        wake_time=parsed.get("wake_time"),
        quality_score=parsed.get("quality_score"),
        nap_minutes=parsed.get("nap_minutes"),
        notes=parsed.get("notes"),
        status="confirmed",
    )
    db.add(record)
    return record


def _materialize_mental(db: AsyncSession, user_id: str, suggestion: Suggestion) -> MentalFitnessLog:
    parsed = suggestion.parsed_data
    record = MentalFitnessLog(
        user_id=user_id,
        source_id=suggestion.input_source_id,
        date=date.today(),
        session_type=parsed.get("session_type", "mood"),
        duration_minutes=parsed.get("duration_minutes"),
        mood_score=parsed.get("mood_score"),
        energy_level=parsed.get("energy_level"),
        distraction_count=parsed.get("distraction_count"),
        flow_state=parsed.get("flow_state"),
        emotional_notes=parsed.get("emotional_notes"),
        status="confirmed",
    )
    db.add(record)
    return record


def _materialize_event(db: AsyncSession, user_id: str, suggestion: Suggestion) -> GenericEvent:
    parsed = suggestion.parsed_data
    record = GenericEvent(
        user_id=user_id,
        source_id=suggestion.input_source_id,
        date=date.today(),
        event_type=parsed.get("event_type", "general"),
        category=parsed.get("category"),
        title=suggestion.body_text,
        data=parsed.get("data", {}),
        status="confirmed",
    )
    db.add(record)
    return record


MATERIALIZE_MAP = {
    "task": ("tasks", _materialize_task),
    "workout": ("fitness", _materialize_fitness),
    "meal": ("nutrition", _materialize_nutrition),
    "sleep": ("sleep", _materialize_sleep),
    "mood": ("mental", _materialize_mental),
    "mental": ("mental", _materialize_mental),
    "event": ("events", _materialize_event),
}


async def approve_suggestion(db: AsyncSession, suggestion: Suggestion) -> dict:
    table_name, materialize_fn = MATERIALIZE_MAP.get(suggestion.type, (None, None))
    if materialize_fn is None:
        raise ValueError(f"Unknown suggestion type: {suggestion.type}")
    record = materialize_fn(db, suggestion.user_id, suggestion)
    suggestion.status = "approved"
    suggestion.resolved_at = datetime.now(UTC)
    await db.flush()
    return {"table": table_name, "id": record.id}
```

- [ ] **Step 4: Add approve route**

Add to `backend/app/domains/suggestions/router.py`, update the import from service to include `approve_suggestion`:

```python
from app.domains.suggestions.service import (
    approve_suggestion,
    bulk_action,
    count_pending,
    dismiss_suggestion,
    get_suggestion,
    list_pending,
    update_suggestion,
)
```

Add the route (before the `/bulk` route):

```python
@router.post("/{suggestion_id}/approve")
async def approve_suggestion_route(
    suggestion_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    suggestion = await get_suggestion(db, current_user.id, suggestion_id)
    if not suggestion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suggestion not found")
    created = await approve_suggestion(db, suggestion)
    return {"approved": True, "created_record": created}
```

Also update `bulk_action` in the service to call `approve_suggestion` for approve actions instead of just setting status:

```python
async def bulk_action(db: AsyncSession, user_id: str, actions: list[dict]) -> int:
    processed = 0
    for action_data in actions:
        suggestion = await get_suggestion(db, user_id, action_data["id"])
        if not suggestion or suggestion.status != "pending":
            continue
        if action_data["action"] == "dismiss":
            await dismiss_suggestion(db, suggestion)
            processed += 1
        elif action_data["action"] == "approve":
            await approve_suggestion(db, suggestion)
            processed += 1
    return processed
```

- [ ] **Step 5: Run tests**

Run: `cd backend && python -m pytest tests/domains/test_suggestions.py -v`

Expected: All 11 tests PASS (7 previous + 4 new).

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/suggestions/service.py backend/app/domains/suggestions/router.py backend/tests/domains/test_suggestions.py
git commit -m "feat: add suggestion approval — materialize into domain tables"
```

---

## Task 6: AI schemas and prompt templates

**Files:**
- Modify: `backend/app/ai/schemas.py`
- Create: `backend/app/ai/prompts.py`

- [ ] **Step 1: Add triage, narration, and weekly summary schemas**

Add to `backend/app/ai/schemas.py` (keep all existing schemas, add at the end):

```python
class TriageResult(BaseModel):
    has_tasks: bool = False
    has_fitness: bool = False
    has_nutrition: bool = False
    has_sleep: bool = False
    has_mental: bool = False
    has_events: bool = False


class ExtractedItem(BaseModel):
    type: str  # "task", "workout", "meal", "sleep", "mood", "mental", "event"
    body_text: str
    parsed_data: dict = {}
    goal_id: str | None = None


class FullExtractionResult(BaseModel):
    items: list[ExtractedItem] = []


class NarrationResult(BaseModel):
    greeting: str
    narration: str
    affirmation: str
    question: str


class TendingGoal(BaseModel):
    goal_id: str
    goal_name: str
    effort_summary: str


class WeeklySummaryResult(BaseModel):
    narrative: str
    patterns: list[dict] = []
    wins: list[str] | None = None
    promises: list[dict] = []
    reflection_question: str
```

- [ ] **Step 2: Create prompt templates**

Create `backend/app/ai/prompts.py`:

```python
import json


WITNESS_FRAMING = (
    "You are Jarvis, a personal life coach AI. "
    "Describe effort, not achievement. Never grade. "
    "Absences are gentle — use '—' or omit, never warn. "
    "Show what the user did, not how far they are from an ideal."
)


def triage_prompt(journal_text: str) -> tuple[str, str]:
    system = (
        f"{WITNESS_FRAMING}\n\n"
        "Determine which life domains are mentioned in this journal entry. "
        "Return JSON with boolean fields: has_tasks, has_fitness, has_nutrition, "
        "has_sleep, has_mental, has_events. "
        "Only set true if the entry explicitly mentions or clearly implies activity in that domain."
    )
    user = f"Journal entry:\n---\n{journal_text}\n---"
    return system, user


def extraction_prompt(
    journal_text: str,
    triaged_domains: dict,
    goals: list[dict],
) -> tuple[str, str]:
    active_domains = [k.replace("has_", "") for k, v in triaged_domains.items() if v]
    goals_block = json.dumps(goals, indent=2) if goals else "No active goals."

    system = (
        f"{WITNESS_FRAMING}\n\n"
        "Extract structured data from this journal entry. "
        "Only extract what is explicitly stated or clearly implied. Never fabricate.\n\n"
        f"Domains to extract: {', '.join(active_domains)}\n\n"
        "For each extracted item, return:\n"
        '- type: one of "task", "workout", "meal", "sleep", "mood", "mental", "event"\n'
        "- body_text: the natural language description (what the user would see)\n"
        "- parsed_data: structured fields relevant to the type\n"
        "  - task: {priority (1-5), due_date (YYYY-MM-DD or null), description, ai_reasoning}\n"
        "  - workout: {log_type, exercise_name, duration_minutes, value, unit, is_pr, notes}\n"
        "  - meal: {meal_type, calories, water_ml, is_cheat_meal, notes}\n"
        "  - sleep: {bed_time (HH:MM), wake_time (HH:MM), quality_score (1-5), nap_minutes, notes}\n"
        "  - mood/mental: {session_type, duration_minutes, mood_score (1-5), energy_level (1-5), emotional_notes}\n"
        "  - event: {event_type, category, data}\n"
        "- goal_id: if the item clearly relates to a user goal, include the goal id. Otherwise omit.\n\n"
        "Return JSON: {items: [...]}\n\n"
        f"User's active goals:\n{goals_block}"
    )
    user = f"Journal entry:\n---\n{journal_text}\n---"
    return system, user


def reparse_prompt(body_text: str, goals: list[dict]) -> tuple[str, str]:
    goals_block = json.dumps(goals, indent=2) if goals else "No active goals."

    system = (
        f"{WITNESS_FRAMING}\n\n"
        "Parse this single item into structured data. Return JSON with:\n"
        "- type: one of \"task\", \"workout\", \"meal\", \"sleep\", \"mood\", \"mental\", \"event\"\n"
        "- body_text: the text as-is\n"
        "- parsed_data: structured fields relevant to the type (see extraction schema)\n"
        "- goal_id: if it clearly relates to a goal, include the id. Otherwise null.\n\n"
        f"User's active goals:\n{goals_block}"
    )
    user = body_text
    return system, user


def narration_prompt(
    user_name: str,
    push_level: int,
    today_data: dict,
    recent_summary: dict | None,
) -> tuple[str, str]:
    system = (
        f"{WITNESS_FRAMING}\n\n"
        f"Generate a Today page greeting for {user_name}. Push level: {push_level}/5.\n\n"
        "Push level guide:\n"
        "- Level 1: gentle witnessing, unconditional affirmation\n"
        "- Level 3: note trends, mention gaps without judgment\n"
        "- Level 5: reference user's own past promises and commitments\n\n"
        "Return JSON with:\n"
        "- greeting: 'Good [morning/afternoon/evening], {name}.'\n"
        "- narration: 1-3 sentences about today's data. Effort language, not achievement.\n"
        "- affirmation: one sentence, unconditional (skip at level 5)\n"
        "- question: one question, always a question\n\n"
        "If no data exists for today, narration should be brief: 'A quiet day so far.'"
    )
    context_parts = [f"Today's data:\n{json.dumps(today_data, indent=2, default=str)}"]
    if recent_summary:
        context_parts.append(f"Recent weekly summary:\n{json.dumps(recent_summary, indent=2, default=str)}")
    user = "\n\n".join(context_parts)
    return system, user


def weekly_summary_prompt(
    user_name: str,
    push_level: int,
    journal_entries: list[dict],
    domain_summaries: dict,
    goals: list[dict],
) -> tuple[str, str]:
    system = (
        f"{WITNESS_FRAMING}\n\n"
        f"Generate a weekly summary for {user_name}. Push level: {push_level}/5.\n\n"
        "Return JSON with:\n"
        "- narrative: 3-5 sentences synthesizing the week (Fraunces tone — warm, reflective)\n"
        "- patterns: [{observation: str, domain: str}] — 2-4 observations\n"
        "- wins: [str] — 2-3 things done (no 'achievements' language). "
        "If fewer than 3 entries this week, set to null.\n"
        "- promises: [{text: str, source_date: 'YYYY-MM-DD'}] — self-commitments the user made\n"
        "- reflection_question: one thoughtful question for the coming week\n\n"
        "If fewer than 3 journal entries, shorten to just narrative + reflection_question. "
        "Set patterns to [], wins to null, promises to []."
    )
    user = (
        f"Journal entries this week:\n{json.dumps(journal_entries, indent=2, default=str)}\n\n"
        f"Domain summaries:\n{json.dumps(domain_summaries, indent=2, default=str)}\n\n"
        f"Active goals:\n{json.dumps(goals, indent=2, default=str)}"
    )
    return system, user
```

- [ ] **Step 3: Commit**

```bash
git add backend/app/ai/schemas.py backend/app/ai/prompts.py
git commit -m "feat: add AI schemas and prompt templates for all 5 prompt types"
```

---

## Task 7: Extraction engine — triage + extract pipeline

**Files:**
- Modify: `backend/app/ai/extraction.py`
- Modify: `backend/app/ai/llm.py`
- Create: `backend/tests/test_extraction.py`

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_extraction.py`:

```python
import json
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.extraction import ExtractionEngine
from app.ai.llm import LiteLLMClient
from app.ai.schemas import FullExtractionResult, TriageResult


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


async def test_triage_identifies_domains():
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)

    triage_json = json.dumps({
        "has_tasks": True,
        "has_fitness": True,
        "has_nutrition": False,
        "has_sleep": False,
        "has_mental": False,
        "has_events": False,
    })

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(triage_json)):
        result = await engine.triage("Went for a run. Need to call amma.")
        assert isinstance(result, TriageResult)
        assert result.has_tasks is True
        assert result.has_fitness is True
        assert result.has_nutrition is False


async def test_extract_returns_items():
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)

    extract_json = json.dumps({
        "items": [
            {
                "type": "task",
                "body_text": "Call amma",
                "parsed_data": {"priority": 3},
                "goal_id": None,
            },
            {
                "type": "workout",
                "body_text": "Went for a 5k run",
                "parsed_data": {"log_type": "workout", "exercise_name": "running", "duration_minutes": 30},
                "goal_id": None,
            },
        ]
    })

    triage = TriageResult(has_tasks=True, has_fitness=True)
    goals = [{"id": "g1", "name": "Run 5k", "description": "Run 5k under 25 min"}]

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(extract_json)):
        result = await engine.extract_from_triage("Went for a run. Need to call amma.", triage, goals)
        assert isinstance(result, FullExtractionResult)
        assert len(result.items) == 2
        assert result.items[0].type == "task"
        assert result.items[1].type == "workout"


async def test_full_pipeline():
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)

    triage_json = json.dumps({
        "has_tasks": True,
        "has_fitness": False,
        "has_nutrition": False,
        "has_sleep": True,
        "has_mental": False,
        "has_events": False,
    })
    extract_json = json.dumps({
        "items": [
            {"type": "task", "body_text": "Call amma", "parsed_data": {"priority": 3}},
            {"type": "sleep", "body_text": "Slept at midnight", "parsed_data": {"bed_time": "00:00"}},
        ]
    })

    call_count = 0

    async def mock_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_json)

    with patch("app.ai.llm.acompletion", side_effect=mock_acompletion):
        result = await engine.run("Journal text", goals=[])
        assert len(result.items) == 2
        assert call_count == 2


async def test_triage_all_false_skips_extraction():
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)

    triage_json = json.dumps({
        "has_tasks": False,
        "has_fitness": False,
        "has_nutrition": False,
        "has_sleep": False,
        "has_mental": False,
        "has_events": False,
    })

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(triage_json)) as mock:
        result = await engine.run("Nothing happened today.", goals=[])
        assert len(result.items) == 0
        assert mock.call_count == 1  # only triage, no extraction


async def test_reparse_single_item():
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)

    reparse_json = json.dumps({
        "type": "task",
        "body_text": "Call amma at 8pm, high priority",
        "parsed_data": {"priority": 4, "due_date": "2026-05-02"},
        "goal_id": None,
    })

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(reparse_json)):
        result = await engine.reparse("Call amma at 8pm, high priority", goals=[])
        assert result.type == "task"
        assert result.parsed_data["priority"] == 4
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_extraction.py -v`

Expected: FAIL — `ExtractionEngine` methods don't exist yet.

- [ ] **Step 3: Implement ExtractionEngine**

Replace the contents of `backend/app/ai/extraction.py`:

```python
from app.ai.llm import LiteLLMClient
from app.ai.prompts import extraction_prompt, reparse_prompt, triage_prompt
from app.ai.schemas import ExtractedItem, FullExtractionResult, TriageResult


class ExtractionEngine:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def triage(self, text: str) -> TriageResult:
        system, user = triage_prompt(text)
        return await self.llm.complete(user, response_model=TriageResult, system_prompt=system)

    async def extract_from_triage(
        self,
        text: str,
        triage: TriageResult,
        goals: list[dict] | None = None,
    ) -> FullExtractionResult:
        triaged_domains = triage.model_dump()
        has_any = any(triaged_domains.values())
        if not has_any:
            return FullExtractionResult(items=[])
        system, user = extraction_prompt(text, triaged_domains, goals or [])
        return await self.llm.complete(user, response_model=FullExtractionResult, system_prompt=system)

    async def run(
        self,
        text: str,
        goals: list[dict] | None = None,
    ) -> FullExtractionResult:
        triage = await self.triage(text)
        return await self.extract_from_triage(text, triage, goals)

    async def reparse(
        self,
        body_text: str,
        goals: list[dict] | None = None,
    ) -> ExtractedItem:
        system, user = reparse_prompt(body_text, goals or [])
        return await self.llm.complete(user, response_model=ExtractedItem, system_prompt=system)
```

- [ ] **Step 4: Run tests**

Run: `cd backend && python -m pytest tests/test_extraction.py -v`

Expected: All 5 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/ai/extraction.py backend/tests/test_extraction.py
git commit -m "feat: implement extraction engine — triage + extract + reparse"
```

---

## Task 8: Journal extract endpoint — wire extraction to suggestions

**Files:**
- Modify: `backend/app/domains/journal/router.py`
- Modify: `backend/app/domains/journal/service.py`
- Modify: `backend/app/domains/journal/schemas.py`
- Modify: `backend/tests/domains/test_journal.py`

- [ ] **Step 1: Write the failing tests**

Add to `backend/tests/domains/test_journal.py`:

```python
import json
from unittest.mock import AsyncMock, patch


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


async def test_extract_creates_suggestions(client, auth_headers):
    # Save an entry first
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Went for a run. Need to call amma."},
    )

    triage_json = json.dumps({
        "has_tasks": True, "has_fitness": True, "has_nutrition": False,
        "has_sleep": False, "has_mental": False, "has_events": False,
    })
    extract_json = json.dumps({"items": [
        {"type": "task", "body_text": "Call amma", "parsed_data": {"priority": 3}, "goal_id": None},
        {"type": "workout", "body_text": "Went for a run", "parsed_data": {"log_type": "workout"}, "goal_id": None},
    ]})

    call_count = 0

    async def mock_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_json)

    with patch("app.ai.llm.acompletion", side_effect=mock_acompletion):
        res = await client.post("/api/journal/2026-05-01/extract", headers=auth_headers)

    assert res.status_code == 200
    assert res.json()["suggestion_count"] == 2

    # Verify suggestions were created
    suggestions = await client.get("/api/suggestions", headers=auth_headers)
    assert len(suggestions.json()) == 2


async def test_extract_without_entry_returns_404(client, auth_headers):
    res = await client.post("/api/journal/2026-01-01/extract", headers=auth_headers)
    assert res.status_code == 404


async def test_re_extract_dismisses_old_suggestions(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Need to call amma."},
    )

    extract_one = json.dumps({"items": [
        {"type": "task", "body_text": "Call amma", "parsed_data": {"priority": 3}, "goal_id": None},
    ]})
    triage_true = json.dumps({
        "has_tasks": True, "has_fitness": False, "has_nutrition": False,
        "has_sleep": False, "has_mental": False, "has_events": False,
    })

    async def mock_first(**kwargs):
        return _mock_llm_response(triage_true)

    call_count = 0

    async def mock_calls(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count % 2 == 1:
            return _mock_llm_response(triage_true)
        return _mock_llm_response(extract_one)

    with patch("app.ai.llm.acompletion", side_effect=mock_calls):
        await client.post("/api/journal/2026-05-01/extract", headers=auth_headers)
        count1 = await client.get("/api/suggestions/count", headers=auth_headers)
        assert count1.json()["count"] == 1

        # Re-extract — old suggestions should be dismissed
        call_count = 0
        await client.post("/api/journal/2026-05-01/extract", headers=auth_headers)
        count2 = await client.get("/api/suggestions/count", headers=auth_headers)
        assert count2.json()["count"] == 1  # still 1, not 2


async def test_extract_sets_extraction_status(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Just a quiet day."},
    )

    triage_json = json.dumps({
        "has_tasks": False, "has_fitness": False, "has_nutrition": False,
        "has_sleep": False, "has_mental": False, "has_events": False,
    })

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(triage_json)):
        await client.post("/api/journal/2026-05-01/extract", headers=auth_headers)

    entry = await client.get("/api/journal/2026-05-01", headers=auth_headers)
    assert entry.json()["extraction_status"] == "extracted"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/domains/test_journal.py::test_extract_creates_suggestions -v`

Expected: FAIL — no `/extract` route.

- [ ] **Step 3: Add ExtractResponse schema**

Add to `backend/app/domains/journal/schemas.py`:

```python
class ExtractResponse(BaseModel):
    suggestion_count: int
```

- [ ] **Step 4: Add extraction logic to journal service**

Add to `backend/app/domains/journal/service.py`:

```python
from app.ai.extraction import ExtractionEngine
from app.ai.llm import LiteLLMClient
from app.config import settings
from app.domains.goals.service import list_goals
from app.domains.suggestions.service import create_suggestion, dismiss_by_input_source


async def trigger_extraction(db: AsyncSession, user_id: str, entry: InputSource) -> int:
    entry.extraction_status = "extracting"
    await db.flush()

    llm = LiteLLMClient(model=settings.extraction_model, api_key=settings.llm_api_key)
    engine = ExtractionEngine(llm)

    goals = await list_goals(db, user_id)
    goals_context = [{"id": g.id, "name": g.name, "description": g.description} for g in goals]

    try:
        result = await engine.run(entry.content, goals=goals_context)
    except Exception:
        entry.extraction_status = "failed"
        await db.flush()
        raise

    # Dismiss old pending suggestions from same input_source
    await dismiss_by_input_source(db, user_id, entry.id)

    # Create new suggestions
    for item in result.items:
        await create_suggestion(db, user_id, {
            "input_source_id": entry.id,
            "type": item.type,
            "body_text": item.body_text,
            "parsed_data": item.parsed_data,
            "goal_id": item.goal_id,
        })

    entry.extraction_status = "extracted"
    await db.flush()
    return len(result.items)
```

- [ ] **Step 5: Add extract route**

Add to `backend/app/domains/journal/router.py` imports:

```python
from app.domains.journal.schemas import ExtractResponse, JournalEntryResponse, JournalSave, JournalSaveResponse
from app.domains.journal.service import get_entry, list_recent, trigger_extraction, upsert_entry
```

Add the route (after `save_entry_route`, before `list_recent_route`):

```python
@router.post("/{entry_date}/extract", response_model=ExtractResponse)
async def extract_entry_route(
    entry_date: Date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    entry = await get_entry(db, current_user.id, entry_date)
    if not entry:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entry not found")
    count = await trigger_extraction(db, current_user.id, entry)
    return ExtractResponse(suggestion_count=count)
```

Note: This route must be defined BEFORE the `/{entry_date}` GET route and AFTER the `/{entry_date}` PUT route. The `/recent` GET route must still come before `/{entry_date}` GET. Recommended order: PUT `/{entry_date}`, POST `/{entry_date}/extract`, GET `/recent`, GET `/{entry_date}`.

- [ ] **Step 6: Run tests**

Run: `cd backend && python -m pytest tests/domains/test_journal.py -v`

Expected: All 11 tests PASS (7 previous + 4 new).

- [ ] **Step 7: Commit**

```bash
git add backend/app/domains/journal/ backend/tests/domains/test_journal.py
git commit -m "feat: add journal extraction endpoint — triage + extract → suggestions"
```

---

## Task 9: Today narration endpoint

**Files:**
- Create: `backend/app/ai/narration.py`
- Create: `backend/tests/test_narration.py`
- Modify: `backend/app/main.py`

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_narration.py`:

```python
import json
from unittest.mock import AsyncMock, patch

import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


async def test_today_returns_narration(client, auth_headers):
    narration_json = json.dumps({
        "greeting": "Good evening, Test.",
        "narration": "A quiet day so far.",
        "affirmation": "That's alright.",
        "question": "What are you carrying from today?",
    })

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(narration_json)):
        res = await client.get("/api/today", headers=auth_headers)

    assert res.status_code == 200
    data = res.json()
    assert data["greeting"] == "Good evening, Test."
    assert data["narration"] == "A quiet day so far."
    assert data["affirmation"] == "That's alright."
    assert data["question"] == "What are you carrying from today?"
    assert isinstance(data["tending"], list)


async def test_today_includes_tending_goals(client, auth_headers, db):
    from datetime import date

    from app.domains.tasks.models import Task

    # Create a goal
    goal_res = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Ship Jarvis", "category": "career"},
    )
    goal_id = goal_res.json()["id"]

    # Create a confirmed task linked to the goal
    res = await client.post(
        "/api/auth/register",
        json={"email": "dummy_for_id@e.com", "password": "p", "name": "D"},
    )
    # Use existing user — get user_id from goal response
    user_id = goal_res.json()["id"]  # we'll get user from the task instead

    # Actually, just add a task via API
    await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Fix auth bug", "goal_id": goal_id, "status": "confirmed"},
    )

    narration_json = json.dumps({
        "greeting": "Good evening, Test.",
        "narration": "You worked on Ship Jarvis today.",
        "affirmation": "That's a good amount of day.",
        "question": "What are you carrying?",
    })

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(narration_json)):
        res = await client.get("/api/today", headers=auth_headers)

    assert res.status_code == 200
    # tending should have the goal
    tending = res.json()["tending"]
    assert len(tending) >= 1
    assert tending[0]["goal_name"] == "Ship Jarvis"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_narration.py -v`

Expected: FAIL — no `/api/today` route.

- [ ] **Step 3: Create narration service**

Create `backend/app/ai/narration.py`:

```python
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import LiteLLMClient
from app.ai.prompts import narration_prompt
from app.ai.schemas import NarrationResult, TendingGoal
from app.config import settings
from app.domains.events.models import GenericEvent
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.goals.models import Goal
from app.domains.mental.models import MentalFitnessLog
from app.domains.nutrition.models import NutritionLog
from app.domains.settings.service import get_or_create
from app.domains.sleep.models import SleepLog
from app.domains.tasks.models import Task


async def _aggregate_today(db: AsyncSession, user_id: str) -> dict:
    today = date.today()
    data: dict = {}

    tasks = await db.execute(
        select(Task).where(Task.user_id == user_id, Task.status == "confirmed", Task.updated_at >= str(today))
    )
    task_list = list(tasks.scalars().all())
    if task_list:
        data["tasks_completed"] = [{"title": t.title, "goal_id": t.goal_id} for t in task_list]

    fitness = await db.execute(
        select(PhysicalFitnessLog).where(
            PhysicalFitnessLog.user_id == user_id, PhysicalFitnessLog.date == today, PhysicalFitnessLog.status == "confirmed"
        )
    )
    fitness_list = list(fitness.scalars().all())
    if fitness_list:
        data["fitness"] = [{"type": f.log_type, "exercise": f.exercise_name, "duration": f.duration_minutes} for f in fitness_list]

    sleep = await db.execute(
        select(SleepLog).where(SleepLog.user_id == user_id, SleepLog.date == today, SleepLog.status == "confirmed")
    )
    sleep_list = list(sleep.scalars().all())
    if sleep_list:
        data["sleep"] = [{"bed_time": str(s.bed_time), "wake_time": str(s.wake_time), "quality": s.quality_score} for s in sleep_list]

    nutrition = await db.execute(
        select(NutritionLog).where(NutritionLog.user_id == user_id, NutritionLog.date == today, NutritionLog.status == "confirmed")
    )
    nutrition_list = list(nutrition.scalars().all())
    if nutrition_list:
        data["nutrition"] = [{"meal_type": n.meal_type, "description": n.description} for n in nutrition_list]

    mental = await db.execute(
        select(MentalFitnessLog).where(
            MentalFitnessLog.user_id == user_id, MentalFitnessLog.date == today, MentalFitnessLog.status == "confirmed"
        )
    )
    mental_list = list(mental.scalars().all())
    if mental_list:
        data["mental"] = [{"type": m.session_type, "mood": m.mood_score, "energy": m.energy_level} for m in mental_list]

    return data


async def _build_tending(db: AsyncSession, user_id: str) -> list[dict]:
    week_ago = date.today() - timedelta(days=7)
    goals_result = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.status == "active")
    )
    goals = list(goals_result.scalars().all())

    tending = []
    for goal in goals:
        task_count = await db.execute(
            select(func.count()).select_from(Task).where(
                Task.user_id == user_id,
                Task.goal_id == goal.id,
                Task.status == "confirmed",
                Task.created_at >= str(week_ago),
            )
        )
        count = task_count.scalar() or 0
        if count > 0:
            tending.append({
                "goal_id": goal.id,
                "goal_name": goal.name,
                "effort_summary": f"worked on this {count} day{'s' if count != 1 else ''} this week",
            })
    return tending


async def generate_today(db: AsyncSession, user_id: str, user_name: str) -> dict:
    user_settings = await get_or_create(db, user_id)
    push_level = user_settings.push_level

    today_data = await _aggregate_today(db, user_id)
    tending = await _build_tending(db, user_id)

    llm = LiteLLMClient(model=settings.llm_model, api_key=settings.llm_api_key)
    system, user = narration_prompt(user_name, push_level, today_data, None)

    try:
        narration = await llm.complete(user, response_model=NarrationResult, system_prompt=system)
    except Exception:
        narration = NarrationResult(
            greeting=f"Good evening, {user_name}.",
            narration="Jarvis is having trouble thinking right now.",
            affirmation="",
            question="",
        )

    return {
        "greeting": narration.greeting,
        "narration": narration.narration,
        "affirmation": narration.affirmation,
        "question": narration.question,
        "tending": tending,
    }
```

- [ ] **Step 4: Create Today route in main.py**

Add a dedicated today router. Create a simple route directly in main.py for now (it's a single endpoint, not a full domain):

Add to `backend/app/main.py` imports:

```python
from app.ai.narration import generate_today
```

Add the route before the health endpoint:

```python
@app.get("/api/today")
async def today_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await generate_today(db, current_user.id, current_user.name)
```

Also add the necessary imports to main.py:

```python
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
```

Note: `get_current_user`, `get_db`, and `User` are already imported indirectly via the routers, but main.py doesn't import them directly. Since `User` and `get_db` are used in the route function signature, they need direct imports. Check if `Depends` is already imported (it is not in the current main.py). Add:

```python
from fastapi import Depends, FastAPI
```

(Replace the existing `from fastapi import FastAPI` import.)

- [ ] **Step 5: Run tests**

Run: `cd backend && python -m pytest tests/test_narration.py -v`

Expected: All 2 tests PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/app/ai/narration.py backend/tests/test_narration.py backend/app/main.py
git commit -m "feat: add Today narration endpoint — LLM-generated greeting + tending goals"
```

---

## Task 10: Weekly summary domain

**Files:**
- Create: `backend/app/domains/weekly_summaries/schemas.py`
- Create: `backend/app/domains/weekly_summaries/service.py`
- Create: `backend/app/domains/weekly_summaries/router.py`
- Create: `backend/tests/domains/test_weekly_summaries.py`
- Modify: `backend/app/main.py`
- Modify: `backend/app/domains/journal/service.py`

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/domains/test_weekly_summaries.py`:

```python
import json
from unittest.mock import AsyncMock, patch

import pytest

from app.domains.weekly_summaries.models import WeeklySummary


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


SUMMARY_JSON = json.dumps({
    "narrative": "A steady week of building.",
    "patterns": [{"observation": "Late nights 3 times", "domain": "sleep"}],
    "wins": ["Shipped auth system", "Ran twice"],
    "promises": [{"text": "Bed by 11", "source_date": "2026-04-27"}],
    "reflection_question": "What would make next week feel lighter?",
})


async def test_generate_summary(client, auth_headers):
    # Save some journal entries first
    await client.put("/api/journal/2026-04-28", headers=auth_headers, json={"text": "Monday entry"})
    await client.put("/api/journal/2026-04-29", headers=auth_headers, json={"text": "Tuesday entry"})
    await client.put("/api/journal/2026-04-30", headers=auth_headers, json={"text": "Wednesday entry"})

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(SUMMARY_JSON)):
        res = await client.post(
            "/api/weekly-summary/generate",
            headers=auth_headers,
            json={"week_start": "2026-04-28"},
        )

    assert res.status_code == 200
    data = res.json()
    assert data["narrative"] == "A steady week of building."
    assert len(data["patterns"]) == 1
    assert len(data["wins"]) == 2
    assert data["reflection_question"] is not None


async def test_get_summary_by_week(client, auth_headers, db):
    from datetime import date

    # Seed a summary directly
    r = await client.post(
        "/api/auth/register",
        json={"email": "seed@e.com", "password": "p", "name": "S"},
    )
    # Use the auth_headers user instead
    # First generate one
    await client.put("/api/journal/2026-04-28", headers=auth_headers, json={"text": "Entry"})

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(SUMMARY_JSON)):
        await client.post(
            "/api/weekly-summary/generate",
            headers=auth_headers,
            json={"week_start": "2026-04-28"},
        )

    res = await client.get("/api/weekly-summary?week=2026-04-28", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["narrative"] == "A steady week of building."


async def test_get_latest_summary(client, auth_headers):
    await client.put("/api/journal/2026-04-28", headers=auth_headers, json={"text": "Entry"})

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(SUMMARY_JSON)):
        await client.post(
            "/api/weekly-summary/generate",
            headers=auth_headers,
            json={"week_start": "2026-04-28"},
        )

    res = await client.get("/api/weekly-summary/latest", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["week_start"] == "2026-04-28"


async def test_get_summary_not_found(client, auth_headers):
    res = await client.get("/api/weekly-summary?week=2020-01-06", headers=auth_headers)
    assert res.status_code == 404


async def test_regenerate_replaces_existing(client, auth_headers):
    await client.put("/api/journal/2026-04-28", headers=auth_headers, json={"text": "Entry"})

    updated_json = json.dumps({
        "narrative": "Updated narrative.",
        "patterns": [],
        "wins": None,
        "promises": [],
        "reflection_question": "What now?",
    })

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(SUMMARY_JSON)):
        await client.post(
            "/api/weekly-summary/generate",
            headers=auth_headers,
            json={"week_start": "2026-04-28"},
        )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(updated_json)):
        await client.post(
            "/api/weekly-summary/generate",
            headers=auth_headers,
            json={"week_start": "2026-04-28"},
        )

    res = await client.get("/api/weekly-summary?week=2026-04-28", headers=auth_headers)
    assert res.json()["narrative"] == "Updated narrative."
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/domains/test_weekly_summaries.py -v`

Expected: FAIL — router not registered.

- [ ] **Step 3: Create schemas**

Create `backend/app/domains/weekly_summaries/schemas.py`:

```python
from datetime import date, datetime

from pydantic import BaseModel


class WeeklySummaryResponse(BaseModel):
    id: str
    week_start: date
    narrative: str
    patterns: list[dict]
    wins: list[str] | None
    promises: list[dict]
    reflection_question: str
    push_level_used: int
    generated_at: datetime

    model_config = {"from_attributes": True}


class GenerateRequest(BaseModel):
    week_start: date
```

- [ ] **Step 4: Create service**

Create `backend/app/domains/weekly_summaries/service.py`:

```python
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import LiteLLMClient
from app.ai.prompts import weekly_summary_prompt
from app.ai.schemas import WeeklySummaryResult
from app.config import settings
from app.core.models import InputSource
from app.domains.goals.models import Goal
from app.domains.settings.service import get_or_create
from app.domains.weekly_summaries.models import WeeklySummary


async def get_by_week(db: AsyncSession, user_id: str, week_start: date) -> WeeklySummary | None:
    result = await db.execute(
        select(WeeklySummary).where(
            WeeklySummary.user_id == user_id,
            WeeklySummary.week_start == week_start,
        )
    )
    return result.scalar_one_or_none()


async def get_latest(db: AsyncSession, user_id: str) -> WeeklySummary | None:
    result = await db.execute(
        select(WeeklySummary)
        .where(WeeklySummary.user_id == user_id)
        .order_by(WeeklySummary.week_start.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def generate(db: AsyncSession, user_id: str, week_start: date) -> WeeklySummary:
    week_end = week_start + timedelta(days=6)

    user_settings = await get_or_create(db, user_id)
    push_level = user_settings.push_level

    # Get journal entries for the week
    entries_result = await db.execute(
        select(InputSource).where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date >= week_start,
            InputSource.date <= week_end,
        ).order_by(InputSource.date)
    )
    entries = list(entries_result.scalars().all())
    journal_entries = [{"date": str(e.date), "text": e.content} for e in entries]

    # Get active goals
    goals_result = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.status == "active")
    )
    goals = [{"id": g.id, "name": g.name, "description": g.description} for g in goals_result.scalars().all()]

    # Get user name for the prompt
    from app.core.auth.service import get_user_by_id
    user = await get_user_by_id(db, user_id)
    user_name = user.name if user else "there"

    llm = LiteLLMClient(model=settings.llm_model, api_key=settings.llm_api_key)
    system, user_msg = weekly_summary_prompt(user_name, push_level, journal_entries, {}, goals)
    result = await llm.complete(user_msg, response_model=WeeklySummaryResult, system_prompt=system)

    # Upsert
    existing = await get_by_week(db, user_id, week_start)
    if existing:
        existing.narrative = result.narrative
        existing.patterns = result.patterns
        existing.wins = result.wins
        existing.promises = result.promises
        existing.reflection_question = result.reflection_question
        existing.push_level_used = push_level
        await db.flush()
        await db.refresh(existing)
        return existing

    summary = WeeklySummary(
        user_id=user_id,
        week_start=week_start,
        narrative=result.narrative,
        patterns=result.patterns,
        wins=result.wins,
        promises=result.promises,
        reflection_question=result.reflection_question,
        push_level_used=push_level,
    )
    db.add(summary)
    await db.flush()
    return summary
```

- [ ] **Step 5: Create router**

Create `backend/app/domains/weekly_summaries/router.py`:

```python
from datetime import date as Date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.weekly_summaries.schemas import GenerateRequest, WeeklySummaryResponse
from app.domains.weekly_summaries.service import generate, get_by_week, get_latest

router = APIRouter(prefix="/api/weekly-summary", tags=["weekly-summary"])


@router.get("/latest", response_model=WeeklySummaryResponse)
async def get_latest_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    summary = await get_latest(db, current_user.id)
    if not summary:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No summaries found")
    return WeeklySummaryResponse.model_validate(summary)


@router.get("", response_model=WeeklySummaryResponse)
async def get_by_week_route(
    week: Date = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    summary = await get_by_week(db, current_user.id, week)
    if not summary:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Summary not found")
    return WeeklySummaryResponse.model_validate(summary)


@router.post("/generate", response_model=WeeklySummaryResponse)
async def generate_route(
    req: GenerateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    summary = await generate(db, current_user.id, req.week_start)
    return WeeklySummaryResponse.model_validate(summary)
```

- [ ] **Step 6: Register router in main.py**

Add to `backend/app/main.py` imports:

```python
from app.domains.weekly_summaries.router import router as weekly_summary_router
```

Add to router registrations:

```python
app.include_router(weekly_summary_router)
```

- [ ] **Step 7: Add Saturday trigger to journal extraction**

Modify `backend/app/domains/journal/service.py` — add Saturday check at the end of `trigger_extraction`:

```python
from datetime import date, timedelta

# ... existing imports ...
from app.domains.weekly_summaries.service import generate as generate_weekly_summary
```

At the end of `trigger_extraction`, after `entry.extraction_status = "extracted"`, add:

```python
    # Trigger weekly summary on Saturday
    if entry.date.weekday() == 5:  # Saturday
        week_start = entry.date - timedelta(days=entry.date.weekday())
        try:
            await generate_weekly_summary(db, user_id, week_start)
        except Exception:
            pass  # weekly summary failure should not fail extraction
```

- [ ] **Step 8: Run tests**

Run: `cd backend && python -m pytest tests/domains/test_weekly_summaries.py -v`

Expected: All 5 tests PASS.

- [ ] **Step 9: Commit**

```bash
git add backend/app/domains/weekly_summaries/ backend/tests/domains/test_weekly_summaries.py backend/app/main.py backend/app/domains/journal/service.py
git commit -m "feat: add weekly summary domain — generate, retrieve, Saturday auto-trigger"
```

---

## Task 11: Widget endpoints

**Files:**
- Create: `backend/app/widgets/__init__.py`
- Create: `backend/app/widgets/router.py`
- Create: `backend/app/widgets/yesterday.py`
- Create: `backend/app/widgets/open_loops.py`
- Create: `backend/app/widgets/patterns.py`
- Create: `backend/app/widgets/body_today.py`
- Create: `backend/app/widgets/open_goals.py`
- Create: `backend/app/widgets/momentum.py`
- Create: `backend/app/widgets/streak.py`
- Create: `backend/app/widgets/week_question.py`
- Create: `backend/app/widgets/related_entry.py`
- Create: `backend/app/widgets/jarvis_memory.py`
- Create: `backend/tests/test_widgets.py`
- Modify: `backend/app/main.py`

- [ ] **Step 1: Write the failing tests**

Create `backend/app/widgets/__init__.py` (empty file).

Create `backend/tests/test_widgets.py`:

```python
import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_yesterday_empty(client, auth_headers):
    res = await client.get("/api/widgets/yesterday", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["entry"] is None


async def test_yesterday_with_entry(client, auth_headers):
    from datetime import date, timedelta

    yesterday = (date.today() - timedelta(days=1)).isoformat()
    await client.put(
        f"/api/journal/{yesterday}",
        headers=auth_headers,
        json={"text": "Yesterday was great."},
    )
    res = await client.get("/api/widgets/yesterday", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["entry"]["text"] == "Yesterday was great."


async def test_open_loops(client, auth_headers):
    res = await client.get("/api/widgets/open-loops", headers=auth_headers)
    assert res.status_code == 200
    assert isinstance(res.json()["tasks"], list)


async def test_patterns(client, auth_headers):
    res = await client.get("/api/widgets/patterns", headers=auth_headers)
    assert res.status_code == 200
    assert isinstance(res.json()["patterns"], list)


async def test_body_today(client, auth_headers):
    res = await client.get("/api/widgets/body-today", headers=auth_headers)
    assert res.status_code == 200
    data = res.json()
    assert "fitness" in data
    assert "nutrition" in data
    assert "sleep" in data


async def test_open_goals(client, auth_headers):
    res = await client.get("/api/widgets/open-goals", headers=auth_headers)
    assert res.status_code == 200
    assert isinstance(res.json()["goals"], list)


async def test_momentum(client, auth_headers):
    res = await client.get("/api/widgets/momentum", headers=auth_headers)
    assert res.status_code == 200
    assert isinstance(res.json()["goals"], list)


async def test_streak(client, auth_headers):
    res = await client.get("/api/widgets/streak", headers=auth_headers)
    assert res.status_code == 200
    assert "days_logged" in res.json()
    assert "total_days" in res.json()


async def test_week_question(client, auth_headers):
    res = await client.get("/api/widgets/week-question", headers=auth_headers)
    assert res.status_code == 200
    assert "question" in res.json()


async def test_related_entry(client, auth_headers):
    res = await client.get("/api/widgets/related-entry", headers=auth_headers)
    assert res.status_code == 200


async def test_jarvis_memory(client, auth_headers):
    res = await client.get("/api/widgets/jarvis-memory", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["memories"] == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_widgets.py -v`

Expected: FAIL — routes not registered.

- [ ] **Step 3: Create widget data fetchers**

Create `backend/app/widgets/yesterday.py`:

```python
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import InputSource


async def fetch(db: AsyncSession, user_id: str) -> dict:
    yesterday = date.today() - timedelta(days=1)
    result = await db.execute(
        select(InputSource).where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date == yesterday,
        )
    )
    entry = result.scalar_one_or_none()
    if entry is None:
        return {"entry": None}
    return {"entry": {"text": entry.content, "date": str(entry.date)}}
```

Create `backend/app/widgets/open_loops.py`:

```python
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tasks.models import Task


async def fetch(db: AsyncSession, user_id: str) -> dict:
    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.status.in_(["confirmed", "pending_review"]),
        ).order_by(Task.created_at.desc()).limit(10)
    )
    tasks = list(result.scalars().all())
    return {"tasks": [{"id": t.id, "title": t.title, "priority": t.priority, "goal_id": t.goal_id} for t in tasks]}
```

Create `backend/app/widgets/patterns.py`:

```python
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.weekly_summaries.models import WeeklySummary


async def fetch(db: AsyncSession, user_id: str) -> dict:
    result = await db.execute(
        select(WeeklySummary)
        .where(WeeklySummary.user_id == user_id)
        .order_by(WeeklySummary.week_start.desc())
        .limit(1)
    )
    summary = result.scalar_one_or_none()
    if summary is None:
        return {"patterns": []}
    return {"patterns": summary.patterns}
```

Create `backend/app/widgets/body_today.py`:

```python
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.nutrition.models import NutritionLog
from app.domains.sleep.models import SleepLog


async def fetch(db: AsyncSession, user_id: str) -> dict:
    today = date.today()

    fitness = await db.execute(
        select(PhysicalFitnessLog).where(
            PhysicalFitnessLog.user_id == user_id, PhysicalFitnessLog.date == today, PhysicalFitnessLog.status == "confirmed"
        )
    )
    nutrition = await db.execute(
        select(NutritionLog).where(
            NutritionLog.user_id == user_id, NutritionLog.date == today, NutritionLog.status == "confirmed"
        )
    )
    sleep = await db.execute(
        select(SleepLog).where(
            SleepLog.user_id == user_id, SleepLog.date == today, SleepLog.status == "confirmed"
        )
    )

    return {
        "fitness": [{"type": f.log_type, "exercise": f.exercise_name, "duration": f.duration_minutes} for f in fitness.scalars().all()],
        "nutrition": [{"meal_type": n.meal_type, "description": n.description} for n in nutrition.scalars().all()],
        "sleep": [{"bed_time": str(s.bed_time), "wake_time": str(s.wake_time), "quality": s.quality_score} for s in sleep.scalars().all()],
    }
```

Create `backend/app/widgets/open_goals.py`:

```python
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.goals.models import Goal
from app.domains.tasks.models import Task


async def fetch(db: AsyncSession, user_id: str) -> dict:
    result = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.status == "active")
    )
    goals = list(result.scalars().all())

    week_ago = date.today() - timedelta(days=7)
    goal_data = []
    for goal in goals:
        count_result = await db.execute(
            select(func.count()).select_from(Task).where(
                Task.user_id == user_id,
                Task.goal_id == goal.id,
                Task.status == "confirmed",
                Task.created_at >= str(week_ago),
            )
        )
        count = count_result.scalar() or 0
        goal_data.append({
            "id": goal.id,
            "name": goal.name,
            "effort_this_week": count,
        })
    return {"goals": goal_data}
```

Create `backend/app/widgets/momentum.py`:

```python
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.goals.models import Goal
from app.domains.tasks.models import Task


async def fetch(db: AsyncSession, user_id: str) -> dict:
    result = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.status == "active")
    )
    goals = list(result.scalars().all())

    today = date.today()
    goal_data = []
    for goal in goals:
        weeks = []
        for w in range(4):
            week_start = today - timedelta(days=today.weekday() + 7 * w)
            week_end = week_start + timedelta(days=6)
            count_result = await db.execute(
                select(func.count()).select_from(Task).where(
                    Task.user_id == user_id,
                    Task.goal_id == goal.id,
                    Task.status == "confirmed",
                    Task.created_at >= str(week_start),
                    Task.created_at <= str(week_end),
                )
            )
            weeks.append(count_result.scalar() or 0)
        goal_data.append({"id": goal.id, "name": goal.name, "weeks": list(reversed(weeks))})
    return {"goals": goal_data}
```

Create `backend/app/widgets/streak.py`:

```python
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import InputSource


async def fetch(db: AsyncSession, user_id: str) -> dict:
    today = date.today()
    four_weeks_ago = today - timedelta(days=28)

    result = await db.execute(
        select(InputSource.date).where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date >= four_weeks_ago,
        ).distinct()
    )
    dates_with_entries = {row[0] for row in result.all()}

    return {
        "days_logged": len(dates_with_entries),
        "total_days": 28,
    }
```

Create `backend/app/widgets/week_question.py`:

```python
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.weekly_summaries.models import WeeklySummary


async def fetch(db: AsyncSession, user_id: str) -> dict:
    result = await db.execute(
        select(WeeklySummary)
        .where(WeeklySummary.user_id == user_id)
        .order_by(WeeklySummary.week_start.desc())
        .limit(1)
    )
    summary = result.scalar_one_or_none()
    if summary is None:
        return {"question": "What are you carrying from this week?"}
    return {"question": summary.reflection_question}
```

Create `backend/app/widgets/related_entry.py`:

```python
from sqlalchemy.ext.asyncio import AsyncSession


async def fetch(db: AsyncSession, user_id: str) -> dict:
    return {"entry": None}
```

Create `backend/app/widgets/jarvis_memory.py`:

```python
from sqlalchemy.ext.asyncio import AsyncSession


async def fetch(db: AsyncSession, user_id: str) -> dict:
    return {"memories": []}
```

- [ ] **Step 4: Create widget router**

Create `backend/app/widgets/router.py`:

```python
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.widgets import (
    body_today,
    jarvis_memory,
    momentum,
    open_goals,
    open_loops,
    patterns,
    related_entry,
    streak,
    week_question,
    yesterday,
)

router = APIRouter(prefix="/api/widgets", tags=["widgets"])


@router.get("/yesterday")
async def yesterday_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await yesterday.fetch(db, current_user.id)


@router.get("/open-loops")
async def open_loops_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await open_loops.fetch(db, current_user.id)


@router.get("/patterns")
async def patterns_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await patterns.fetch(db, current_user.id)


@router.get("/body-today")
async def body_today_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await body_today.fetch(db, current_user.id)


@router.get("/open-goals")
async def open_goals_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await open_goals.fetch(db, current_user.id)


@router.get("/momentum")
async def momentum_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await momentum.fetch(db, current_user.id)


@router.get("/streak")
async def streak_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await streak.fetch(db, current_user.id)


@router.get("/week-question")
async def week_question_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await week_question.fetch(db, current_user.id)


@router.get("/related-entry")
async def related_entry_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await related_entry.fetch(db, current_user.id)


@router.get("/jarvis-memory")
async def jarvis_memory_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await jarvis_memory.fetch(db, current_user.id)
```

- [ ] **Step 5: Register router in main.py**

Add to `backend/app/main.py` imports:

```python
from app.widgets.router import router as widgets_router
```

Add to router registrations:

```python
app.include_router(widgets_router)
```

- [ ] **Step 6: Run tests**

Run: `cd backend && python -m pytest tests/test_widgets.py -v`

Expected: All 12 tests PASS.

- [ ] **Step 7: Commit**

```bash
git add backend/app/widgets/ backend/tests/test_widgets.py backend/app/main.py
git commit -m "feat: add widget endpoints — 10 widgets for companion rail"
```

---

## Task 12: Remove old review module

**Files:**
- Delete: `backend/app/core/review/router.py`
- Delete: `backend/app/core/review/service.py`
- Delete: `backend/tests/test_review.py`
- Modify: `backend/app/main.py`

- [ ] **Step 1: Remove review router from main.py**

Remove these from `backend/app/main.py`:

```python
from app.core.review.router import router as review_router
```

```python
app.include_router(review_router)
```

- [ ] **Step 2: Delete review files**

```bash
rm backend/app/core/review/router.py
rm backend/app/core/review/service.py
rm backend/tests/test_review.py
```

Keep `backend/app/core/review/__init__.py` if needed for package resolution, or remove the entire directory:

```bash
rm -r backend/app/core/review/
```

- [ ] **Step 3: Run full test suite**

Run: `cd backend && python -m pytest -v`

Expected: All tests PASS. The review tests are gone and nothing else should depend on the review module.

- [ ] **Step 4: Commit**

```bash
git add -A backend/app/core/review/ backend/tests/test_review.py backend/app/main.py
git commit -m "chore: remove old review module — replaced by suggestions"
```

---

## Task 13: Suggestion inline edit with re-parse

**Files:**
- Modify: `backend/app/domains/suggestions/router.py`
- Modify: `backend/app/domains/suggestions/service.py`
- Modify: `backend/tests/domains/test_suggestions.py`

- [ ] **Step 1: Write the failing test**

Add to `backend/tests/domains/test_suggestions.py`:

```python
async def test_edit_triggers_reparse(client, seed_suggestions):
    headers, _, s1, _, _ = seed_suggestions

    reparse_json = json.dumps({
        "type": "task",
        "body_text": "Call amma at 8pm, high priority, before Friday",
        "parsed_data": {"priority": 4, "due_date": "2026-05-02"},
        "goal_id": None,
    })

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(reparse_json)):
        res = await client.patch(
            f"/api/suggestions/{s1.id}",
            headers=headers,
            json={"body_text": "Call amma at 8pm, high priority, before Friday"},
        )

    assert res.status_code == 200
    assert res.json()["body_text"] == "Call amma at 8pm, high priority, before Friday"
    assert res.json()["parsed_data"]["priority"] == 4
```

Add the necessary imports at the top of the test file:

```python
import json
from unittest.mock import AsyncMock, patch
```

And the helper function:

```python
def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/domains/test_suggestions.py::test_edit_triggers_reparse -v`

Expected: FAIL — the current PATCH endpoint updates body_text but does not re-parse.

- [ ] **Step 3: Add re-parse logic to suggestion update**

Add to `backend/app/domains/suggestions/service.py`:

```python
from app.ai.extraction import ExtractionEngine
from app.ai.llm import LiteLLMClient
from app.config import settings
from app.domains.goals.service import list_goals


async def reparse_suggestion(db: AsyncSession, suggestion: Suggestion, new_body: str) -> Suggestion:
    llm = LiteLLMClient(model=settings.extraction_model, api_key=settings.llm_api_key)
    engine = ExtractionEngine(llm)

    goals = await list_goals(db, suggestion.user_id)
    goals_context = [{"id": g.id, "name": g.name, "description": g.description} for g in goals]

    result = await engine.reparse(new_body, goals=goals_context)

    suggestion.body_text = result.body_text
    suggestion.type = result.type
    suggestion.parsed_data = result.parsed_data
    suggestion.goal_id = result.goal_id
    await db.flush()
    await db.refresh(suggestion)
    return suggestion
```

- [ ] **Step 4: Update the PATCH route to use re-parse**

Modify the `update_suggestion_route` in `backend/app/domains/suggestions/router.py`:

```python
from app.domains.suggestions.service import (
    approve_suggestion,
    bulk_action,
    count_pending,
    dismiss_suggestion,
    get_suggestion,
    list_pending,
    reparse_suggestion,
    update_suggestion,
)
```

```python
@router.patch("/{suggestion_id}", response_model=SuggestionResponse)
async def update_suggestion_route(
    suggestion_id: str,
    req: SuggestionEdit,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    suggestion = await get_suggestion(db, current_user.id, suggestion_id)
    if not suggestion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suggestion not found")
    try:
        updated = await reparse_suggestion(db, suggestion, req.body_text)
    except Exception:
        raise HTTPException(status_code=422, detail="Couldn't parse — try rephrasing")
    return SuggestionResponse.model_validate(updated)
```

- [ ] **Step 5: Run tests**

Run: `cd backend && python -m pytest tests/domains/test_suggestions.py -v`

Expected: All 12 tests PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/suggestions/service.py backend/app/domains/suggestions/router.py backend/tests/domains/test_suggestions.py
git commit -m "feat: add suggestion inline edit with LLM re-parse"
```

---

## Task 14: Audit logging for all LLM calls

**Files:**
- Modify: `backend/app/ai/extraction.py`
- Modify: `backend/app/ai/narration.py`
- Modify: `backend/app/domains/weekly_summaries/service.py`

This task adds audit log entries after each LLM call. The `AiAuditLog` model and router already exist from Phase 1.

- [ ] **Step 1: Create an audit helper**

Add a helper function. Create `backend/app/ai/audit.py`:

```python
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audit.models import AiAuditLog


async def log_llm_call(
    db: AsyncSession,
    user_id: str,
    action_type: str,
    input_summary: str,
    output_data: dict,
    model_used: str,
    source_id: str | None = None,
) -> None:
    log = AiAuditLog(
        user_id=user_id,
        source_id=source_id,
        action_type=action_type,
        input_summary=input_summary[:500],
        output_data=output_data,
        model_used=model_used,
    )
    db.add(log)
    await db.flush()
```

- [ ] **Step 2: Add audit logging to journal extraction**

Modify `backend/app/domains/journal/service.py` `trigger_extraction` to log after each LLM call. Update the function to call audit logging:

Add import:

```python
from app.ai.audit import log_llm_call
from app.config import settings
```

After the `engine.run(...)` call succeeds, add:

```python
    await log_llm_call(
        db, user_id, "extract", entry.content[:500],
        {"item_count": len(result.items)}, settings.extraction_model, source_id=entry.id,
    )
```

- [ ] **Step 3: Add audit logging to narration**

Modify `backend/app/ai/narration.py` `generate_today` — after the LLM call:

Add import:

```python
from app.ai.audit import log_llm_call
```

After the `llm.complete(...)` call (in the try block), add:

```python
        await log_llm_call(
            db, user_id, "narration", "today page",
            narration.model_dump(), settings.llm_model,
        )
```

- [ ] **Step 4: Add audit logging to weekly summary**

Modify `backend/app/domains/weekly_summaries/service.py` `generate` — after the LLM call:

Add import:

```python
from app.ai.audit import log_llm_call
```

After the `llm.complete(...)` call, add:

```python
    await log_llm_call(
        db, user_id, "weekly_summary", f"week of {week_start}",
        result.model_dump(), settings.llm_model,
    )
```

- [ ] **Step 5: Run full test suite**

Run: `cd backend && python -m pytest -v`

Expected: All tests PASS. Audit logging is additive — it doesn't change behavior.

- [ ] **Step 6: Commit**

```bash
git add backend/app/ai/audit.py backend/app/domains/journal/service.py backend/app/ai/narration.py backend/app/domains/weekly_summaries/service.py
git commit -m "feat: add audit logging for all LLM calls"
```

---

## Task 15: Final verification and lint

**Files:** None new — verification only.

- [ ] **Step 1: Run full test suite**

Run: `cd backend && python -m pytest -v`

Expected: All tests PASS.

- [ ] **Step 2: Run linter**

Run: `cd backend && ruff check . && ruff format --check .`

Fix any issues.

- [ ] **Step 3: Run format**

Run: `cd backend && ruff format .`

- [ ] **Step 4: Re-run tests after formatting**

Run: `cd backend && python -m pytest -v`

Expected: All tests still PASS.

- [ ] **Step 5: Commit if any formatting changes**

```bash
git add -A
git commit -m "chore: Phase 2 backend lint + format"
```
