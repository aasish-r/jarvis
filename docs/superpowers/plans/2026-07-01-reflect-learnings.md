# Reflect Learnings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `Reflect -> Learnings`, where journal-derived self-knowledge is stored as learnings with followed, drifted, and noticed evidence.

**Architecture:** Add a small `learnings` backend domain with two tables: `learnings` and `learning_evidence`. Reuse the existing suggestions review flow for journal-extracted learning proposals, and pass active learnings as read-only context to journal extraction and day planning. Add a warm, compact frontend page under the existing Reflect navigation.

**Tech Stack:** FastAPI, SQLAlchemy async ORM, Alembic, Pydantic v2, pytest, React, TypeScript, TanStack Query, Tailwind.

---

## File Structure

Create:

- `backend/alembic/versions/2026_07_01_reflect_learnings.py` — creates `learnings` and `learning_evidence`.
- `backend/app/domains/learnings/__init__.py` — domain package marker.
- `backend/app/domains/learnings/models.py` — SQLAlchemy models.
- `backend/app/domains/learnings/schemas.py` — request/response schemas and validators.
- `backend/app/domains/learnings/service.py` — CRUD, evidence counts, extraction/planner context helpers.
- `backend/app/domains/learnings/router.py` — `/api/learnings` endpoints.
- `backend/tests/domains/test_learnings.py` — API, materialization, and context tests.
- `frontend/src/api/learnings.ts` — API client.
- `frontend/src/hooks/useLearnings.ts` — query/mutation hook.
- `frontend/src/pages/Learnings.tsx` — Learnings page.
- `frontend/src/__tests__/pages/Learnings.test.tsx` — page behavior tests.

Modify:

- `backend/app/main.py` — include learnings router.
- `backend/app/domains/suggestions/service.py` — materialize `learning` and `learning_evidence` suggestion types.
- `backend/app/ai/prompts.py` — accept learnings context and add extraction instructions.
- `backend/app/ai/extraction.py` — load active learnings for journal reflection.
- `backend/app/ai/extractors/generic.py` — pass learnings to `extraction_prompt`.
- `backend/app/ai/day_planner.py` — append active learnings context to prompt.
- `backend/tests/test_day_planner.py` — verify planner prompt includes active learnings.
- `backend/tests/test_extraction.py` or `backend/tests/test_extraction_wellbeing_grounding.py` — verify extraction prompt includes active learnings.
- `frontend/src/App.tsx` — add route.
- `frontend/src/components/TopNav.tsx` — add Reflect menu item and page mapping.
- `frontend/src/types/api.ts` — add learning types and `PageId`.
- `frontend/src/components/BellCard.tsx` — render useful details for learning suggestion types.
- `frontend/src/__tests__/App.test.tsx` or `frontend/src/__tests__/pages/Learnings.test.tsx` — route/nav coverage.

---

### Task 1: Backend Learning Domain

**Files:**
- Create: `backend/alembic/versions/2026_07_01_reflect_learnings.py`
- Create: `backend/app/domains/learnings/__init__.py`
- Create: `backend/app/domains/learnings/models.py`
- Create: `backend/app/domains/learnings/schemas.py`
- Create: `backend/app/domains/learnings/service.py`
- Create: `backend/app/domains/learnings/router.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/domains/test_learnings.py`

- [ ] **Step 1: Write failing API tests**

Create `backend/tests/domains/test_learnings.py`:

```python
import pytest

_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "learnings@example.com",
            "password": _TEST_PASSWORD,
            "name": "Test",
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_create_learning_and_list_counts(client, auth_headers):
    created = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={
            "title": "Don't put a high bar to start",
            "lesson": "A 30 minute start is still useful momentum.",
            "trigger_pattern": "Waiting for a perfect 1 hour session.",
            "reframe": "Starting small beats skipping.",
            "jarvis_reminder": "Suggest a shorter recovery block.",
            "tags": ["focus", "planning"],
        },
    )
    assert created.status_code == 200, created.text
    learning_id = created.json()["id"]

    evidence = await client.post(
        f"/api/learnings/{learning_id}/evidence",
        headers=auth_headers,
        json={
            "occurred_on": "2026-07-01",
            "polarity": "followed",
            "summary": "Did 30 minutes and got the draft moving.",
            "quote": "30 minutes work got a lot done",
        },
    )
    assert evidence.status_code == 200, evidence.text

    listed = await client.get("/api/learnings", headers=auth_headers)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert len(body) == 1
    assert body[0]["title"] == "Don't put a high bar to start"
    assert body[0]["evidence_counts"] == {
        "followed": 1,
        "drifted": 0,
        "noticed": 0,
    }


async def test_learning_detail_splits_evidence(client, auth_headers):
    created = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Trust yourself at the start", "lesson": "The fear is not evidence."},
    )
    assert created.status_code == 200, created.text
    learning_id = created.json()["id"]

    for polarity in ["followed", "drifted", "noticed"]:
        res = await client.post(
            f"/api/learnings/{learning_id}/evidence",
            headers=auth_headers,
            json={
                "occurred_on": "2026-07-01",
                "polarity": polarity,
                "summary": f"{polarity} example",
            },
        )
        assert res.status_code == 200, res.text

    detail = await client.get(f"/api/learnings/{learning_id}", headers=auth_headers)
    assert detail.status_code == 200, detail.text
    assert [e["polarity"] for e in detail.json()["evidence"]] == [
        "followed",
        "drifted",
        "noticed",
    ]


async def test_archive_hides_learning_from_active_list(client, auth_headers):
    created = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Start smaller", "lesson": "Small starts count."},
    )
    learning_id = created.json()["id"]

    archived = await client.delete(f"/api/learnings/{learning_id}", headers=auth_headers)
    assert archived.status_code == 200, archived.text

    active = await client.get("/api/learnings", headers=auth_headers)
    assert active.status_code == 200, active.text
    assert active.json() == []

    all_items = await client.get("/api/learnings?status=archived", headers=auth_headers)
    assert all_items.status_code == 200, all_items.text
    assert all_items.json()[0]["status"] == "archived"


async def test_invalid_evidence_polarity_rejected(client, auth_headers):
    created = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Start smaller", "lesson": "Small starts count."},
    )
    res = await client.post(
        f"/api/learnings/{created.json()['id']}/evidence",
        headers=auth_headers,
        json={
            "occurred_on": "2026-07-01",
            "polarity": "bad",
            "summary": "invalid",
        },
    )
    assert res.status_code == 422
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
cd backend && venv/bin/pytest tests/domains/test_learnings.py -q
```

Expected: tests fail because `/api/learnings` does not exist.

- [ ] **Step 3: Add migration**

Create `backend/alembic/versions/2026_07_01_reflect_learnings.py`:

```python
"""add reflect learnings

Revision ID: reflect_learnings_20260701
Revises: add_life_area_and_goal_parent_20260701
Create Date: 2026-07-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "reflect_learnings_20260701"
down_revision: str | Sequence[str] | None = "add_life_area_and_goal_parent_20260701"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "learnings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("lesson", sa.Text(), nullable=False),
        sa.Column("trigger_pattern", sa.Text(), nullable=True),
        sa.Column("reframe", sa.Text(), nullable=True),
        sa.Column("jarvis_reminder", sa.Text(), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_learnings_user_status", "learnings", ["user_id", "status"])

    op.create_table(
        "learning_evidence",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "learning_id",
            sa.String(36),
            sa.ForeignKey("learnings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("input_source_id", sa.String(36), sa.ForeignKey("input_sources.id"), nullable=True),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("polarity", sa.String(20), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_learning_evidence_user_learning_date",
        "learning_evidence",
        ["user_id", "learning_id", "occurred_on"],
    )


def downgrade() -> None:
    op.drop_index("ix_learning_evidence_user_learning_date", table_name="learning_evidence")
    op.drop_table("learning_evidence")
    op.drop_index("ix_learnings_user_status", table_name="learnings")
    op.drop_table("learnings")
```

- [ ] **Step 4: Add models**

Create `backend/app/domains/learnings/__init__.py` as an empty file.

Create `backend/app/domains/learnings/models.py`:

```python
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.models import Base


class Learning(Base):
    __tablename__ = "learnings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    lesson: Mapped[str] = mapped_column(Text, nullable=False)
    trigger_pattern: Mapped[str | None] = mapped_column(Text, nullable=True)
    reframe: Mapped[str | None] = mapped_column(Text, nullable=True)
    jarvis_reminder: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    evidence: Mapped[list["LearningEvidence"]] = relationship(
        back_populates="learning", cascade="all, delete-orphan"
    )


class LearningEvidence(Base):
    __tablename__ = "learning_evidence"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    learning_id: Mapped[str] = mapped_column(
        ForeignKey("learnings.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    input_source_id: Mapped[str | None] = mapped_column(
        ForeignKey("input_sources.id"), nullable=True
    )
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False)
    polarity: Mapped[str] = mapped_column(String(20), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    learning: Mapped[Learning] = relationship(back_populates="evidence")
```

- [ ] **Step 5: Add schemas**

Create `backend/app/domains/learnings/schemas.py`:

```python
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

EvidencePolarity = Literal["followed", "drifted", "noticed"]
LearningStatus = Literal["active", "archived"]


def _strip_required(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


class EvidenceCounts(BaseModel):
    followed: int = 0
    drifted: int = 0
    noticed: int = 0


class LearningCreate(BaseModel):
    title: str
    lesson: str
    trigger_pattern: str | None = None
    reframe: str | None = None
    jarvis_reminder: str | None = None
    tags: list[str] = Field(default_factory=list)

    @field_validator("title", "lesson")
    @classmethod
    def _required_text(cls, value: str) -> str:
        return _strip_required(value)


class LearningUpdate(BaseModel):
    title: str | None = None
    lesson: str | None = None
    trigger_pattern: str | None = None
    reframe: str | None = None
    jarvis_reminder: str | None = None
    tags: list[str] | None = None
    status: LearningStatus | None = None

    @field_validator("title", "lesson")
    @classmethod
    def _optional_required_text(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return _strip_required(value)


class EvidenceCreate(BaseModel):
    occurred_on: date
    polarity: EvidencePolarity
    summary: str
    quote: str | None = None
    input_source_id: str | None = None

    @field_validator("summary")
    @classmethod
    def _summary_required(cls, value: str) -> str:
        return _strip_required(value)


class EvidenceUpdate(BaseModel):
    occurred_on: date | None = None
    polarity: EvidencePolarity | None = None
    summary: str | None = None
    quote: str | None = None

    @field_validator("summary")
    @classmethod
    def _summary_required(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return _strip_required(value)


class EvidenceResponse(BaseModel):
    id: str
    learning_id: str
    user_id: str
    input_source_id: str | None
    occurred_on: date
    polarity: str
    summary: str
    quote: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LearningResponse(BaseModel):
    id: str
    user_id: str
    title: str
    lesson: str
    trigger_pattern: str | None
    reframe: str | None
    jarvis_reminder: str | None
    tags: list[str]
    status: str
    evidence_counts: EvidenceCounts = Field(default_factory=EvidenceCounts)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LearningDetailResponse(LearningResponse):
    evidence: list[EvidenceResponse] = Field(default_factory=list)
```

- [ ] **Step 6: Add service**

Create `backend/app/domains/learnings/service.py`:

```python
from collections import Counter
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.learnings.models import Learning, LearningEvidence

POLARITIES = ("followed", "drifted", "noticed")


async def list_learnings(
    db: AsyncSession, user_id: str, status: str | None = "active"
) -> list[tuple[Learning, dict[str, int]]]:
    stmt = select(Learning).where(Learning.user_id == user_id)
    if status is not None:
        stmt = stmt.where(Learning.status == status)
    stmt = stmt.order_by(Learning.updated_at.desc())
    result = await db.execute(stmt)
    learnings = list(result.scalars().all())
    counts = await evidence_counts(db, user_id, [l.id for l in learnings])
    return [(l, counts.get(l.id, _empty_counts())) for l in learnings]


async def evidence_counts(
    db: AsyncSession, user_id: str, learning_ids: list[str]
) -> dict[str, dict[str, int]]:
    if not learning_ids:
        return {}
    result = await db.execute(
        select(
            LearningEvidence.learning_id,
            LearningEvidence.polarity,
            func.count(LearningEvidence.id),
        )
        .where(
            LearningEvidence.user_id == user_id,
            LearningEvidence.learning_id.in_(learning_ids),
        )
        .group_by(LearningEvidence.learning_id, LearningEvidence.polarity)
    )
    by_learning: dict[str, Counter[str]] = {}
    for learning_id, polarity, count in result.all():
        by_learning.setdefault(learning_id, Counter())[polarity] = count
    return {
        learning_id: {p: by_learning.get(learning_id, Counter()).get(p, 0) for p in POLARITIES}
        for learning_id in learning_ids
    }


def _empty_counts() -> dict[str, int]:
    return {p: 0 for p in POLARITIES}


async def get_learning(db: AsyncSession, user_id: str, learning_id: str) -> Learning | None:
    result = await db.execute(
        select(Learning).where(Learning.id == learning_id, Learning.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def get_learning_detail(
    db: AsyncSession, user_id: str, learning_id: str
) -> tuple[Learning, dict[str, int], list[LearningEvidence]] | None:
    learning = await get_learning(db, user_id, learning_id)
    if learning is None:
        return None
    counts = await evidence_counts(db, user_id, [learning.id])
    result = await db.execute(
        select(LearningEvidence)
        .where(
            LearningEvidence.user_id == user_id,
            LearningEvidence.learning_id == learning.id,
        )
        .order_by(LearningEvidence.occurred_on.desc(), LearningEvidence.created_at.desc())
    )
    return learning, counts.get(learning.id, _empty_counts()), list(result.scalars().all())


async def create_learning(db: AsyncSession, user_id: str, data: dict) -> Learning:
    learning = Learning(user_id=user_id, **data)
    db.add(learning)
    await db.flush()
    await db.refresh(learning)
    return learning


async def update_learning(db: AsyncSession, learning: Learning, data: dict) -> Learning:
    if not data:
        return learning
    for key in {
        "title",
        "lesson",
        "trigger_pattern",
        "reframe",
        "jarvis_reminder",
        "tags",
        "status",
    }:
        if key in data:
            setattr(learning, key, data[key])
    await db.flush()
    await db.refresh(learning)
    return learning


async def archive_learning(db: AsyncSession, learning: Learning) -> Learning:
    learning.status = "archived"
    await db.flush()
    await db.refresh(learning)
    return learning


async def create_evidence(
    db: AsyncSession, user_id: str, learning_id: str, data: dict
) -> LearningEvidence:
    evidence = LearningEvidence(user_id=user_id, learning_id=learning_id, **data)
    db.add(evidence)
    await db.flush()
    await db.refresh(evidence)
    return evidence


async def get_evidence(
    db: AsyncSession, user_id: str, learning_id: str, evidence_id: str
) -> LearningEvidence | None:
    result = await db.execute(
        select(LearningEvidence).where(
            LearningEvidence.id == evidence_id,
            LearningEvidence.user_id == user_id,
            LearningEvidence.learning_id == learning_id,
        )
    )
    return result.scalar_one_or_none()


async def update_evidence(db: AsyncSession, evidence: LearningEvidence, data: dict) -> LearningEvidence:
    if not data:
        return evidence
    for key in {"occurred_on", "polarity", "summary", "quote"}:
        if key in data:
            setattr(evidence, key, data[key])
    await db.flush()
    await db.refresh(evidence)
    return evidence


async def delete_evidence(db: AsyncSession, evidence: LearningEvidence) -> None:
    await db.delete(evidence)
    await db.flush()


async def active_learnings_context(db: AsyncSession, user_id: str, limit: int = 8) -> list[dict]:
    result = await db.execute(
        select(Learning)
        .where(Learning.user_id == user_id, Learning.status == "active")
        .order_by(Learning.updated_at.desc())
        .limit(limit)
    )
    learnings = list(result.scalars().all())
    if not learnings:
        return []

    evidence_result = await db.execute(
        select(LearningEvidence)
        .where(
            LearningEvidence.user_id == user_id,
            LearningEvidence.learning_id.in_([l.id for l in learnings]),
        )
        .order_by(LearningEvidence.occurred_on.desc(), LearningEvidence.created_at.desc())
    )
    evidence_by_learning: dict[str, list[LearningEvidence]] = {}
    for ev in evidence_result.scalars().all():
        evidence_by_learning.setdefault(ev.learning_id, [])
        if len(evidence_by_learning[ev.learning_id]) < 3:
            evidence_by_learning[ev.learning_id].append(ev)

    return [
        {
            "id": l.id,
            "title": l.title,
            "lesson": l.lesson,
            "trigger_pattern": l.trigger_pattern,
            "reframe": l.reframe,
            "jarvis_reminder": l.jarvis_reminder,
            "recent_evidence": [
                {
                    "polarity": ev.polarity,
                    "summary": ev.summary,
                    "occurred_on": ev.occurred_on.isoformat(),
                }
                for ev in evidence_by_learning.get(l.id, [])
            ],
        }
        for l in learnings
    ]


async def materialize_learning_suggestion(
    db: AsyncSession, user_id: str, parsed: dict
) -> Learning:
    return await create_learning(
        db,
        user_id,
        {
            "title": parsed["title"],
            "lesson": parsed["lesson"],
            "trigger_pattern": parsed.get("trigger_pattern"),
            "reframe": parsed.get("reframe"),
            "jarvis_reminder": parsed.get("jarvis_reminder"),
            "tags": parsed.get("tags") or [],
        },
    )


async def materialize_learning_evidence_suggestion(
    db: AsyncSession,
    user_id: str,
    parsed: dict,
    *,
    input_source_id: str | None,
    fallback_date: date,
) -> LearningEvidence:
    learning = await get_learning(db, user_id, parsed["learning_id"])
    if learning is None or learning.status != "active":
        raise ValueError("Learning not found")
    return await create_evidence(
        db,
        user_id,
        learning.id,
        {
            "input_source_id": input_source_id,
            "occurred_on": date.fromisoformat(parsed.get("occurred_on") or fallback_date.isoformat()),
            "polarity": parsed["polarity"],
            "summary": parsed["summary"],
            "quote": parsed.get("quote"),
        },
    )
```

- [ ] **Step 7: Add router**

Create `backend/app/domains/learnings/router.py`:

```python
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.learnings.schemas import (
    EvidenceCreate,
    EvidenceResponse,
    EvidenceUpdate,
    LearningCreate,
    LearningDetailResponse,
    LearningResponse,
    LearningUpdate,
)
from app.domains.learnings.service import (
    archive_learning,
    create_evidence,
    create_learning,
    delete_evidence,
    get_evidence,
    get_learning,
    get_learning_detail,
    list_learnings,
    update_evidence,
    update_learning,
)

router = APIRouter(prefix="/api/learnings", tags=["learnings"])


def _learning_response(learning, counts) -> LearningResponse:
    return LearningResponse.model_validate(learning).model_copy(
        update={"evidence_counts": counts}
    )


@router.get("", response_model=list[LearningResponse])
async def list_learnings_route(
    status: str | None = "active",
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items = await list_learnings(db, current_user.id, status=status)
    return [_learning_response(learning, counts) for learning, counts in items]


@router.post("", response_model=LearningResponse)
async def create_learning_route(
    req: LearningCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    learning = await create_learning(db, current_user.id, req.model_dump())
    return _learning_response(learning, {"followed": 0, "drifted": 0, "noticed": 0})


@router.get("/{learning_id}", response_model=LearningDetailResponse)
async def get_learning_route(
    learning_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    detail = await get_learning_detail(db, current_user.id, learning_id)
    if detail is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Learning not found")
    learning, counts, evidence = detail
    base = _learning_response(learning, counts)
    return LearningDetailResponse(**base.model_dump(), evidence=evidence)


@router.patch("/{learning_id}", response_model=LearningResponse)
async def update_learning_route(
    learning_id: str,
    req: LearningUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    learning = await get_learning(db, current_user.id, learning_id)
    if learning is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Learning not found")
    updated = await update_learning(db, learning, req.model_dump(exclude_unset=True))
    detail = await get_learning_detail(db, current_user.id, updated.id)
    assert detail is not None
    _, counts, _ = detail
    return _learning_response(updated, counts)


@router.delete("/{learning_id}")
async def archive_learning_route(
    learning_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    learning = await get_learning(db, current_user.id, learning_id)
    if learning is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Learning not found")
    await archive_learning(db, learning)
    return {"ok": True}


@router.post("/{learning_id}/evidence", response_model=EvidenceResponse)
async def create_evidence_route(
    learning_id: str,
    req: EvidenceCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    learning = await get_learning(db, current_user.id, learning_id)
    if learning is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Learning not found")
    evidence = await create_evidence(db, current_user.id, learning.id, req.model_dump())
    return EvidenceResponse.model_validate(evidence)


@router.patch("/{learning_id}/evidence/{evidence_id}", response_model=EvidenceResponse)
async def update_evidence_route(
    learning_id: str,
    evidence_id: str,
    req: EvidenceUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    evidence = await get_evidence(db, current_user.id, learning_id, evidence_id)
    if evidence is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence not found")
    updated = await update_evidence(db, evidence, req.model_dump(exclude_unset=True))
    return EvidenceResponse.model_validate(updated)


@router.delete("/{learning_id}/evidence/{evidence_id}")
async def delete_evidence_route(
    learning_id: str,
    evidence_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    evidence = await get_evidence(db, current_user.id, learning_id, evidence_id)
    if evidence is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence not found")
    await delete_evidence(db, evidence)
    return {"ok": True}
```

- [ ] **Step 8: Include router**

Modify `backend/app/main.py`:

```python
from app.domains.learnings.router import router as learnings_router
```

Add beside the other domain routers:

```python
app.include_router(learnings_router)
```

- [ ] **Step 9: Run backend domain tests**

Run:

```bash
cd backend && venv/bin/pytest tests/domains/test_learnings.py -q
```

Expected: all tests pass.

- [ ] **Step 10: Commit**

```bash
git add backend/alembic/versions/2026_07_01_reflect_learnings.py backend/app/domains/learnings backend/app/main.py backend/tests/domains/test_learnings.py
git commit -m "feat: add reflect learnings domain"
```

---

### Task 2: Suggestion Materialization And Journal Learning Context

**Files:**
- Modify: `backend/app/domains/suggestions/service.py`
- Modify: `backend/app/ai/prompts.py`
- Modify: `backend/app/ai/extraction.py`
- Modify: `backend/app/ai/extractors/generic.py`
- Test: `backend/tests/domains/test_learnings.py`
- Test: `backend/tests/test_extraction.py`

- [ ] **Step 1: Add failing suggestion materialization tests**

Append to `backend/tests/domains/test_learnings.py`:

```python
async def test_approve_learning_suggestion_creates_learning(client, auth_headers, db):
    from app.domains.suggestions.models import Suggestion

    user_res = await client.get("/api/auth/me", headers=auth_headers)
    user_id = user_res.json()["id"]
    suggestion = Suggestion(
        user_id=user_id,
        type="learning",
        body_text="Don't put a high bar to start",
        parsed_data={
            "title": "Don't put a high bar to start",
            "lesson": "A 30 minute start is still useful momentum.",
            "trigger_pattern": "Waiting for a perfect 1 hour session.",
            "reframe": "Starting small beats skipping.",
            "jarvis_reminder": "Suggest a shorter recovery block.",
            "tags": ["focus", "planning"],
        },
    )
    db.add(suggestion)
    await db.flush()
    suggestion_id = suggestion.id

    approved = await client.post(f"/api/suggestions/{suggestion_id}/approve", headers=auth_headers)
    assert approved.status_code == 200, approved.text
    assert approved.json()["created_record"]["table"] == "learnings"

    listed = await client.get("/api/learnings", headers=auth_headers)
    assert listed.json()[0]["title"] == "Don't put a high bar to start"


async def test_approve_learning_evidence_suggestion_creates_evidence(client, auth_headers, db):
    from app.domains.suggestions.models import Suggestion

    learning = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Start smaller", "lesson": "Small starts count."},
    )
    learning_id = learning.json()["id"]

    user_res = await client.get("/api/auth/me", headers=auth_headers)
    user_id = user_res.json()["id"]
    suggestion = Suggestion(
        user_id=user_id,
        type="learning_evidence",
        body_text="Skipped because there was no full hour.",
        parsed_data={
            "learning_id": learning_id,
            "occurred_on": "2026-07-01",
            "polarity": "drifted",
            "summary": "Skipped because there was no full hour.",
            "quote": "no full hour",
        },
    )
    db.add(suggestion)
    await db.flush()
    suggestion_id = suggestion.id

    approved = await client.post(f"/api/suggestions/{suggestion_id}/approve", headers=auth_headers)
    assert approved.status_code == 200, approved.text
    assert approved.json()["created_record"]["table"] == "learning_evidence"

    detail = await client.get(f"/api/learnings/{learning_id}", headers=auth_headers)
    assert detail.json()["evidence_counts"]["drifted"] == 1
```

- [ ] **Step 2: Run materialization tests to verify they fail**

Run:

```bash
cd backend && venv/bin/pytest tests/domains/test_learnings.py -k "suggestion" -q
```

Expected: failures with `Unknown suggestion type`.

- [ ] **Step 3: Add materializers**

Modify `backend/app/domains/suggestions/service.py`.

Add:

```python
async def _materialize_learning(db: AsyncSession, user_id: str, suggestion: Suggestion):
    from app.domains.learnings.service import materialize_learning_suggestion

    return await materialize_learning_suggestion(db, user_id, suggestion.parsed_data or {})


async def _materialize_learning_evidence(db: AsyncSession, user_id: str, suggestion: Suggestion):
    from app.domains.learnings.service import materialize_learning_evidence_suggestion

    fallback_date = date.today()
    if suggestion.input_source_id:
        from app.core.models import InputSource

        result = await db.execute(
            select(InputSource).where(
                InputSource.id == suggestion.input_source_id,
                InputSource.user_id == user_id,
            )
        )
        source = result.scalar_one_or_none()
        if source and source.date:
            fallback_date = source.date
    return await materialize_learning_evidence_suggestion(
        db,
        user_id,
        suggestion.parsed_data or {},
        input_source_id=suggestion.input_source_id,
        fallback_date=fallback_date,
    )
```

Add to `MATERIALIZE_MAP`:

```python
"learning": ("learnings", _materialize_learning),
"learning_evidence": ("learning_evidence", _materialize_learning_evidence),
```

- [ ] **Step 4: Run materialization tests**

Run:

```bash
cd backend && venv/bin/pytest tests/domains/test_learnings.py -k "suggestion" -q
```

Expected: tests pass.

- [ ] **Step 5: Add failing prompt unit test**

Append to `backend/tests/test_extraction.py`:

```python
from app.ai.prompts import extraction_prompt


def test_extraction_prompt_includes_active_learnings_context():
    system, _ = extraction_prompt(
        "I skipped because I did not have a full hour.",
        {"has_journal_reflection": True},
        goals=[],
        today=None,
        active_learnings=[
            {
                "id": "learn-1",
                "title": "Don't put a high bar to start",
                "lesson": "A 30 minute start is still useful momentum.",
                "trigger_pattern": "Waiting for a perfect 1 hour session.",
                "reframe": "Starting small beats skipping.",
                "jarvis_reminder": "Suggest a shorter recovery block.",
                "recent_evidence": [
                    {
                        "polarity": "followed",
                        "summary": "Did 30 minutes and got moving.",
                        "occurred_on": "2026-06-28",
                    }
                ],
            }
        ],
    )
    assert "Active learnings" in system
    assert "learning_evidence" in system
    assert "Don't put a high bar to start" in system
    assert "followed | drifted | noticed" in system
```

- [ ] **Step 6: Run prompt test to verify it fails**

Run:

```bash
cd backend && venv/bin/pytest tests/test_extraction.py::test_extraction_prompt_includes_active_learnings_context -q
```

Expected: fails because `extraction_prompt` does not accept `active_learnings`.

- [ ] **Step 7: Extend prompt signature**

Modify `backend/app/ai/prompts.py`.

Change `extraction_prompt(...)` signature to include:

```python
    active_learnings: list[dict] | None = None,
```

Before `system = (...)`, add:

```python
    learnings_block = ""
    if active_learnings:
        learnings_block = (
            "\n\nActive learnings from prior journal reflection:\n"
            f"{json.dumps(active_learnings, indent=2, default=str)}\n"
            "You may emit `learning_evidence` when this entry clearly follows, drifts from, "
            "or notices an existing learning. Use polarity exactly as followed | drifted | noticed. "
            "Set parsed_data.learning_id, parsed_data.polarity, parsed_data.summary, "
            "and optional parsed_data.quote. You may emit `learning` for a genuinely new durable lesson. "
            "Do not infer learnings from vague mood alone."
        )
```

In the item type list, add `learning` and `learning_evidence`:

```python
'- type: one of "task", "task_action", "workout", "weight", "meal", "meal_skip", '
'"sleep", "mood", "mental", "event", "goal_progress", "fitness_milestone", '
'"learning", "learning_evidence"\n'
```

After `goal_progress` schema guidance, add:

```python
        "  - learning: {title, lesson, trigger_pattern, reframe, jarvis_reminder, tags}\n"
        "  - learning_evidence: {learning_id, occurred_on (YYYY-MM-DD or null), "
        "polarity ('followed'|'drifted'|'noticed'), summary, quote}\n"
```

Append `f"{learnings_block}"` near the end of the system prompt, after `wellbeing_block`.

- [ ] **Step 8: Pass active learnings through extraction**

Modify `backend/app/ai/extraction.py`.

Inside `run`, near wellbeing context loading, add:

```python
        active_learnings: list[dict] = []
        if triage.has_journal_reflection and db is not None and user_id:
            try:
                from app.domains.learnings.service import active_learnings_context

                active_learnings = await active_learnings_context(db, user_id)
            except Exception:
                logger.exception("Failed to load learnings context user=%s", user_id)
                active_learnings = []
```

When calling `self.generic_extractor.extract(...)`, pass:

```python
                    active_learnings=active_learnings,
```

Modify `backend/app/ai/extractors/generic.py`.

Add parameter:

```python
        active_learnings: list[dict] | None = None,
```

Pass to `extraction_prompt`:

```python
            active_learnings=active_learnings or [],
```

Also update `ExtractionEngine.extract_from_triage(...)` to accept and pass `active_learnings` so legacy tests can use the same path.

- [ ] **Step 9: Run prompt and learning tests**

Run:

```bash
cd backend && venv/bin/pytest tests/test_extraction.py::test_extraction_prompt_includes_active_learnings_context tests/domains/test_learnings.py -q
```

Expected: all selected tests pass.

- [ ] **Step 10: Commit**

```bash
git add backend/app/domains/suggestions/service.py backend/app/ai/prompts.py backend/app/ai/extraction.py backend/app/ai/extractors/generic.py backend/tests/domains/test_learnings.py backend/tests/test_extraction.py
git commit -m "feat: extract journal learnings through suggestions"
```

---

### Task 3: Day Planner Learning Context

**Files:**
- Modify: `backend/app/ai/day_planner.py`
- Test: `backend/tests/test_day_planner.py`

- [ ] **Step 1: Add failing planner prompt test**

Append to `backend/tests/test_day_planner.py`:

```python
from datetime import date

from app.ai.day_planner import DayPlanner
from app.domains.planner.schemas import DayPlan


@pytest.mark.asyncio
async def test_day_planner_prompt_includes_active_learnings(monkeypatch, db, sample_user):
    captured = {}

    async def fake_context(db, user_id, limit=8):
        return [
            {
                "id": "learn-1",
                "title": "Don't put a high bar to start",
                "lesson": "A 30 minute start is still useful momentum.",
                "trigger_pattern": "Waiting for a perfect 1 hour session.",
                "reframe": "Starting small beats skipping.",
                "jarvis_reminder": "Suggest a shorter recovery block.",
                "recent_evidence": [],
            }
        ]

    async def fake_complete(prompt, response_model, system_prompt=None, temperature=0.3):
        captured["prompt"] = prompt
        return response_model(
            blocks=[],
            skipped_tasks=[],
            plan_summary="Plan lightly.",
        )

    monkeypatch.setattr("app.domains.learnings.service.active_learnings_context", fake_context)
    planner = DayPlanner(type("LLM", (), {"complete": fake_complete, "model": "test"})())

    day_plan = DayPlan(
        date=date(2026, 7, 1),
        scheduled_blocks=[],
        gcal_events=[],
        unscheduled_tasks=[],
        guidelines=[],
    )
    result = await planner.generate(db, sample_user.id, day_plan)

    assert result["error"] is False
    assert "Relevant learnings" in captured["prompt"]
    assert "Don't put a high bar to start" in captured["prompt"]
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
cd backend && venv/bin/pytest tests/test_day_planner.py::test_day_planner_prompt_includes_active_learnings -q
```

Expected: fails because the prompt has no learnings section.

- [ ] **Step 3: Add planner context**

Modify `backend/app/ai/day_planner.py`.

Inside `DayPlanner.generate`, after feedback context:

```python
        learnings_context = await _get_active_learnings_context(db, user_id)
        if learnings_context:
            user_msg += f"\n\nRelevant learnings:\n{learnings_context}"
```

Add helper near `_get_recent_feedback`:

```python
async def _get_active_learnings_context(db: AsyncSession, user_id: str) -> str | None:
    from app.domains.learnings.service import active_learnings_context

    learnings = await active_learnings_context(db, user_id)
    if not learnings:
        return None
    formatted = [
        {
            "title": item["title"],
            "lesson": item["lesson"],
            "trigger_pattern": item.get("trigger_pattern"),
            "reframe": item.get("reframe"),
            "jarvis_reminder": item.get("jarvis_reminder"),
            "recent_evidence": item.get("recent_evidence", []),
        }
        for item in learnings
    ]
    return json.dumps(formatted, indent=2)
```

Add to `DAY_PLAN_SYSTEM` scheduling heuristics:

```python
    "- Use relevant learnings as gentle context when they directly match the day's constraints; "
    "do not mention every learning.\n"
```

- [ ] **Step 4: Run planner test**

Run:

```bash
cd backend && venv/bin/pytest tests/test_day_planner.py::test_day_planner_prompt_includes_active_learnings -q
```

Expected: test passes.

- [ ] **Step 5: Commit**

```bash
git add backend/app/ai/day_planner.py backend/tests/test_day_planner.py
git commit -m "feat: include learnings in day planner context"
```

---

### Task 4: Frontend Learnings Page

**Files:**
- Create: `frontend/src/api/learnings.ts`
- Create: `frontend/src/hooks/useLearnings.ts`
- Create: `frontend/src/pages/Learnings.tsx`
- Create: `frontend/src/__tests__/pages/Learnings.test.tsx`
- Modify: `frontend/src/types/api.ts`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/components/TopNav.tsx`

- [ ] **Step 1: Add API types**

Modify `frontend/src/types/api.ts`:

```ts
export type EvidencePolarity = "followed" | "drifted" | "noticed";

export interface EvidenceCounts {
  followed: number;
  drifted: number;
  noticed: number;
}

export interface LearningEvidence {
  id: string;
  learning_id: string;
  user_id: string;
  input_source_id: string | null;
  occurred_on: string;
  polarity: EvidencePolarity;
  summary: string;
  quote: string | null;
  created_at: string;
}

export interface Learning {
  id: string;
  user_id: string;
  title: string;
  lesson: string;
  trigger_pattern: string | null;
  reframe: string | null;
  jarvis_reminder: string | null;
  tags: string[];
  status: string;
  evidence_counts: EvidenceCounts;
  created_at: string;
  updated_at: string;
}

export interface LearningDetail extends Learning {
  evidence: LearningEvidence[];
}

export interface LearningCreate {
  title: string;
  lesson: string;
  trigger_pattern?: string | null;
  reframe?: string | null;
  jarvis_reminder?: string | null;
  tags?: string[];
}

export type LearningPatch = Partial<LearningCreate> & { status?: "active" | "archived" };

export interface LearningEvidenceCreate {
  occurred_on: string;
  polarity: EvidencePolarity;
  summary: string;
  quote?: string | null;
  input_source_id?: string | null;
}
```

Add `"learnings"` to `PageId`.

- [ ] **Step 2: Add API client**

Create `frontend/src/api/learnings.ts`:

```ts
import type {
  Learning,
  LearningCreate,
  LearningDetail,
  LearningEvidence,
  LearningEvidenceCreate,
  LearningPatch,
} from "../types/api";
import api from "./client";

export async function listLearnings(
  status: "active" | "archived" = "active",
): Promise<Learning[]> {
  const res = await api.get<Learning[]>("/learnings", { params: { status } });
  return res.data;
}

export async function getLearning(id: string): Promise<LearningDetail> {
  const res = await api.get<LearningDetail>(`/learnings/${id}`);
  return res.data;
}

export async function createLearning(payload: LearningCreate): Promise<Learning> {
  const res = await api.post<Learning>("/learnings", payload);
  return res.data;
}

export async function updateLearning(id: string, patch: LearningPatch): Promise<Learning> {
  const res = await api.patch<Learning>(`/learnings/${id}`, patch);
  return res.data;
}

export async function archiveLearning(id: string): Promise<void> {
  await api.delete(`/learnings/${id}`);
}

export async function createLearningEvidence(
  learningId: string,
  payload: LearningEvidenceCreate,
): Promise<LearningEvidence> {
  const res = await api.post<LearningEvidence>(
    `/learnings/${learningId}/evidence`,
    payload,
  );
  return res.data;
}
```

- [ ] **Step 3: Add hook**

Create `frontend/src/hooks/useLearnings.ts`:

```ts
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  archiveLearning,
  createLearning,
  createLearningEvidence,
  getLearning,
  listLearnings,
  updateLearning,
} from "../api/learnings";
import type {
  Learning,
  LearningCreate,
  LearningEvidenceCreate,
  LearningPatch,
} from "../types/api";

const LIST_KEY = ["learnings", "active"] as const;

export function useLearnings(selectedId: string | null) {
  const queryClient = useQueryClient();

  const listQuery = useQuery({
    queryKey: LIST_KEY,
    queryFn: () => listLearnings("active"),
  });

  const detailQuery = useQuery({
    queryKey: ["learning", selectedId],
    queryFn: () => getLearning(selectedId as string),
    enabled: Boolean(selectedId),
  });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: LIST_KEY });
    if (selectedId) queryClient.invalidateQueries({ queryKey: ["learning", selectedId] });
  };

  const create = useMutation({
    mutationFn: (payload: LearningCreate) => createLearning(payload),
    onSuccess: invalidate,
  });

  const update = useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: LearningPatch }) =>
      updateLearning(id, patch),
    onSuccess: invalidate,
  });

  const archive = useMutation({
    mutationFn: (id: string) => archiveLearning(id),
    onSuccess: invalidate,
  });

  const addEvidence = useMutation({
    mutationFn: ({
      learningId,
      payload,
    }: {
      learningId: string;
      payload: LearningEvidenceCreate;
    }) => createLearningEvidence(learningId, payload),
    onSuccess: invalidate,
  });

  return {
    learnings: (listQuery.data ?? []) as Learning[],
    selected: detailQuery.data ?? null,
    loading: listQuery.isLoading,
    detailLoading: detailQuery.isLoading,
    isError: listQuery.isError,
    create: create.mutateAsync,
    update: update.mutateAsync,
    archive: archive.mutateAsync,
    addEvidence: addEvidence.mutateAsync,
    refetch: listQuery.refetch,
  };
}
```

- [ ] **Step 4: Add page**

Create `frontend/src/pages/Learnings.tsx`:

```tsx
import { useEffect, useState } from "react";
import { useLearnings } from "../hooks/useLearnings";
import type { EvidencePolarity, Learning } from "../types/api";

const POLARITIES: EvidencePolarity[] = ["followed", "drifted", "noticed"];

export function Learnings() {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const { learnings, selected, loading, isError, refetch, create, archive } =
    useLearnings(selectedId);

  useEffect(() => {
    if (!selectedId && learnings.length > 0) {
      setSelectedId(learnings[0].id);
    }
  }, [learnings, selectedId]);

  async function handleQuickCreate() {
    const title = window.prompt("Learning title");
    if (!title?.trim()) return;
    const lesson = window.prompt("What should Jarvis remember?", title);
    if (!lesson?.trim()) return;
    const created = await create({ title: title.trim(), lesson: lesson.trim() });
    setSelectedId(created.id);
  }

  if (loading) {
    return <p className="text-sm italic text-text-dim">Loading...</p>;
  }

  if (isError) {
    return (
      <div className="max-w-[880px] mx-auto">
        <h1 className="font-serif text-[22px] text-text-primary">Learnings</h1>
        <p className="text-sm text-text-muted mt-2">Could not load learnings.</p>
        <button onClick={() => refetch()} className="text-xs text-accent-gold hover:underline mt-2">
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="max-w-[980px] mx-auto">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">
            Learnings
          </h1>
          <p className="text-sm text-text-muted mt-2">
            Patterns from your journal that Jarvis should remember.
          </p>
        </div>
        <button onClick={handleQuickCreate} className="text-xs text-accent-gold hover:underline">
          + New learning
        </button>
      </div>

      {learnings.length === 0 ? (
        <div className="bg-bg-edit border-2 border-dashed border-border-default rounded-md p-8 text-center">
          <h2 className="font-serif text-[18px] font-normal text-text-primary mb-2">
            No learnings yet
          </h2>
          <p className="text-sm text-text-muted mb-5">
            Save lessons from journal entries so Jarvis can reinforce them later.
          </p>
          <button onClick={handleQuickCreate} className="text-xs text-accent-gold hover:underline">
            + Add your first learning
          </button>
        </div>
      ) : (
        <div className="grid gap-5 lg:grid-cols-[minmax(280px,0.9fr)_minmax(0,1.1fr)]">
          <div className="space-y-3">
            {learnings.map((learning) => (
              <LearningCard
                key={learning.id}
                learning={learning}
                selected={learning.id === selectedId}
                onSelect={() => setSelectedId(learning.id)}
              />
            ))}
          </div>

          <div>
            {selected ? (
              <LearningDetailPanel
                learning={selected}
                onArchive={async () => {
                  await archive(selected.id);
                  setSelectedId(null);
                }}
              />
            ) : (
              <p className="text-sm italic text-text-dim">Select a learning.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function LearningCard({
  learning,
  selected,
  onSelect,
}: {
  learning: Learning;
  selected: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      className={`w-full text-left bg-bg-card border rounded-md p-4 hover:border-accent-gold-soft ${
        selected ? "border-accent-gold-soft" : "border-border-default"
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <h2 className="text-sm font-medium text-text-primary">{learning.title}</h2>
        <span className="text-[11px] text-text-dim">
          {Object.values(learning.evidence_counts).reduce((a, b) => a + b, 0)} notices
        </span>
      </div>
      <p className="text-xs text-text-muted mt-2 line-clamp-2">
        {learning.reframe || learning.lesson}
      </p>
      <EvidenceChips counts={learning.evidence_counts} />
    </button>
  );
}

function EvidenceChips({ counts }: { counts: Learning["evidence_counts"] }) {
  return (
    <div className="flex flex-wrap gap-1.5 mt-3">
      <span className="text-[11px] px-2 py-0.5 rounded-full bg-[#e9f5ec] text-text-muted">
        Followed {counts.followed}
      </span>
      <span className="text-[11px] px-2 py-0.5 rounded-full bg-[#f7e9df] text-text-muted">
        Drifted {counts.drifted}
      </span>
      <span className="text-[11px] px-2 py-0.5 rounded-full bg-bg-chip text-text-muted">
        Noticed {counts.noticed}
      </span>
    </div>
  );
}

function LearningDetailPanel({
  learning,
  onArchive,
}: {
  learning: Learning & { evidence?: Array<any> };
  onArchive: () => void;
}) {
  const evidence = learning.evidence ?? [];
  return (
    <div className="bg-bg-card border border-border-default rounded-md p-5">
      <div className="flex items-start justify-between gap-4">
        <div>
          <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-2">
            Selected learning
          </p>
          <h2 className="font-serif text-[20px] text-text-primary">{learning.title}</h2>
        </div>
        <button onClick={onArchive} className="text-xs text-text-muted hover:text-accent-red">
          Archive
        </button>
      </div>

      <Section label="Lesson" value={learning.lesson} />
      <Section label="Trigger pattern" value={learning.trigger_pattern} />
      <Section label="Reframe" value={learning.reframe} />
      <Section label="Jarvis reminder" value={learning.jarvis_reminder} />

      <div className="grid md:grid-cols-3 gap-3 mt-5">
        {POLARITIES.map((polarity) => (
          <div key={polarity} className="border border-border-subtle rounded-md p-3">
            <h3 className="text-xs font-medium text-text-primary capitalize">{polarity}</h3>
            <div className="mt-2 space-y-2">
              {evidence.filter((e) => e.polarity === polarity).length === 0 ? (
                <p className="text-xs italic text-text-dim">No evidence yet.</p>
              ) : (
                evidence
                  .filter((e) => e.polarity === polarity)
                  .map((e) => (
                    <p key={e.id} className="text-xs text-text-muted">
                      {e.occurred_on}: {e.summary}
                    </p>
                  ))
              )}
            </div>
          </div>
        ))}
      </div>

      <div className="mt-5 border-t border-border-subtle pt-4">
        <h3 className="text-xs font-medium text-text-primary">Where this can help next</h3>
        <p className="text-xs text-text-muted mt-2">
          Planner and journal extraction can use this as context when the same pattern appears.
        </p>
      </div>
    </div>
  );
}

function Section({ label, value }: { label: string; value: string | null }) {
  if (!value) return null;
  return (
    <div className="mt-4">
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim">{label}</p>
      <p className="text-sm text-text-secondary mt-1">{value}</p>
    </div>
  );
}
```

- [ ] **Step 5: Wire route and nav**

Modify `frontend/src/App.tsx`:

```tsx
import { Learnings } from "./pages/Learnings";
```

Add route:

```tsx
<Route path="/learnings" element={<Learnings />} />
```

Modify `frontend/src/components/TopNav.tsx`:

```ts
const PATH_TO_PAGE: Record<string, PageId> = {
  "/": "today",
  "/journal": "journal",
  "/learnings": "learnings",
  "/goals": "goals",
  "/progress": "progress",
  "/weekly-summary": "weekly_summary",
  "/tasks": "tasks",
  "/planner": "planner",
  "/settings": "settings",
};
```

Add Reflect item:

```ts
{ label: "Learnings", path: "/learnings" },
```

Add match path:

```ts
matchPaths: ["/journal", "/learnings", "/weekly-summary"],
```

- [ ] **Step 6: Add frontend tests**

Create `frontend/src/__tests__/pages/Learnings.test.tsx`:

```tsx
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { Learnings } from "../../pages/Learnings";

vi.mock("../../api/learnings", () => ({
  listLearnings: vi.fn(async () => [
    {
      id: "learn-1",
      user_id: "user-1",
      title: "Don't put a high bar to start",
      lesson: "A 30 minute start is still useful momentum.",
      trigger_pattern: "Waiting for a perfect 1 hour session.",
      reframe: "Starting small beats skipping.",
      jarvis_reminder: "Suggest a shorter recovery block.",
      tags: ["focus"],
      status: "active",
      evidence_counts: { followed: 1, drifted: 1, noticed: 1 },
      created_at: "2026-07-01T00:00:00",
      updated_at: "2026-07-01T00:00:00",
    },
  ]),
  getLearning: vi.fn(async () => ({
    id: "learn-1",
    user_id: "user-1",
    title: "Don't put a high bar to start",
    lesson: "A 30 minute start is still useful momentum.",
    trigger_pattern: "Waiting for a perfect 1 hour session.",
    reframe: "Starting small beats skipping.",
    jarvis_reminder: "Suggest a shorter recovery block.",
    tags: ["focus"],
    status: "active",
    evidence_counts: { followed: 1, drifted: 1, noticed: 1 },
    created_at: "2026-07-01T00:00:00",
    updated_at: "2026-07-01T00:00:00",
    evidence: [
      {
        id: "ev-1",
        learning_id: "learn-1",
        user_id: "user-1",
        input_source_id: null,
        occurred_on: "2026-07-01",
        polarity: "followed",
        summary: "Did 30 minutes and got moving.",
        quote: null,
        created_at: "2026-07-01T00:00:00",
      },
    ],
  })),
  createLearning: vi.fn(),
  updateLearning: vi.fn(),
  archiveLearning: vi.fn(),
  createLearningEvidence: vi.fn(),
}));

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <Learnings />
    </QueryClientProvider>,
  );
}

test("renders learning cards and evidence counts", async () => {
  renderPage();
  expect(await screen.findByText("Don't put a high bar to start")).toBeInTheDocument();
  expect(screen.getByText("Followed 1")).toBeInTheDocument();
  expect(screen.getByText("Drifted 1")).toBeInTheDocument();
  expect(screen.getByText("Noticed 1")).toBeInTheDocument();
});

test("selecting learning shows detail evidence", async () => {
  renderPage();
  await userEvent.click(await screen.findByText("Don't put a high bar to start"));
  expect(await screen.findByText("Did 30 minutes and got moving.")).toBeInTheDocument();
  expect(screen.getByText("Jarvis reminder")).toBeInTheDocument();
});
```

- [ ] **Step 7: Run frontend tests**

Run:

```bash
cd frontend && npm test -- --run src/__tests__/pages/Learnings.test.tsx
```

Expected: tests pass.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/api/learnings.ts frontend/src/hooks/useLearnings.ts frontend/src/pages/Learnings.tsx frontend/src/__tests__/pages/Learnings.test.tsx frontend/src/types/api.ts frontend/src/App.tsx frontend/src/components/TopNav.tsx
git commit -m "feat: add reflect learnings page"
```

---

### Task 5: Bell Card Details For Learning Suggestions

**Files:**
- Modify: `frontend/src/components/BellCard.tsx`
- Test: `frontend/src/__tests__/BellCard.test.tsx`

- [ ] **Step 1: Add failing BellCard tests**

Append to `frontend/src/__tests__/BellCard.test.tsx`:

```tsx
test("renders learning suggestion details", () => {
  render(
    <BellCard
      suggestion={{
        id: "s1",
        type: "learning",
        body_text: "Don't put a high bar to start",
        parsed_data: {
          lesson: "A 30 minute start is still useful momentum.",
          trigger_pattern: "Waiting for a perfect 1 hour session.",
          reframe: "Starting small beats skipping.",
        },
        goal_id: null,
        goal_name: null,
        input_source_id: "journal-1",
        created_at: new Date().toISOString(),
      }}
      expanded
      onToggleExpand={() => {}}
      onApprove={() => {}}
      onDismiss={() => {}}
      onEdit={() => {}}
    />,
  );
  expect(screen.getByText("A 30 minute start is still useful momentum.")).toBeInTheDocument();
  expect(screen.getByText("Starting small beats skipping.")).toBeInTheDocument();
});

test("renders learning evidence suggestion details", () => {
  render(
    <BellCard
      suggestion={{
        id: "s2",
        type: "learning_evidence",
        body_text: "Skipped because there was no full hour.",
        parsed_data: {
          polarity: "drifted",
          summary: "Skipped because there was no full hour.",
          quote: "no full hour",
        },
        goal_id: null,
        goal_name: null,
        input_source_id: "journal-1",
        created_at: new Date().toISOString(),
      }}
      expanded
      onToggleExpand={() => {}}
      onApprove={() => {}}
      onDismiss={() => {}}
      onEdit={() => {}}
    />,
  );
  expect(screen.getByText("drifted")).toBeInTheDocument();
  expect(screen.getByText("Skipped because there was no full hour.")).toBeInTheDocument();
});
```

- [ ] **Step 2: Run BellCard tests to verify they fail**

Run:

```bash
cd frontend && npm test -- --run src/__tests__/BellCard.test.tsx
```

Expected: new tests fail because generic details are too raw or labels are missing.

- [ ] **Step 3: Add detail renderers**

Modify `frontend/src/components/BellCard.tsx`.

In `SuggestionDetails`:

```tsx
  if (type === "learning") return <LearningDetails parsedData={parsed_data} />;
  if (type === "learning_evidence")
    return <LearningEvidenceDetails parsedData={parsed_data} />;
```

Add:

```tsx
function LearningDetails({ parsedData }: { parsedData: Record<string, unknown> }) {
  return (
    <div className="text-xs text-text-secondary space-y-2">
      <DetailLine label="Lesson" value={parsedData.lesson} />
      <DetailLine label="Trigger" value={parsedData.trigger_pattern} />
      <DetailLine label="Reframe" value={parsedData.reframe} />
      <DetailLine label="Reminder" value={parsedData.jarvis_reminder} />
    </div>
  );
}

function LearningEvidenceDetails({ parsedData }: { parsedData: Record<string, unknown> }) {
  return (
    <div className="text-xs text-text-secondary space-y-2">
      <span className="inline-flex px-2 py-0.5 rounded-full bg-bg-chip text-text-muted">
        {formatValue(parsedData.polarity)}
      </span>
      <DetailLine label="Summary" value={parsedData.summary} />
      <DetailLine label="Quote" value={parsedData.quote} />
    </div>
  );
}

function DetailLine({ label, value }: { label: string; value: unknown }) {
  if (value === null || value === undefined || value === "") return null;
  return (
    <p>
      <span className="text-text-dim">{label}: </span>
      {formatValue(value)}
    </p>
  );
}
```

- [ ] **Step 4: Run BellCard tests**

Run:

```bash
cd frontend && npm test -- --run src/__tests__/BellCard.test.tsx
```

Expected: tests pass.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/BellCard.tsx frontend/src/__tests__/BellCard.test.tsx
git commit -m "feat: render learning suggestion details"
```

---

### Task 6: Integration Verification

**Files:**
- No new source files unless earlier tests reveal a real defect.

- [ ] **Step 1: Run backend learning, extraction, and planner tests**

Run:

```bash
cd backend && venv/bin/pytest tests/domains/test_learnings.py tests/test_extraction.py tests/test_day_planner.py -q
```

Expected: all selected tests pass.

- [ ] **Step 2: Run frontend learning and bell tests**

Run:

```bash
cd frontend && npm test -- --run src/__tests__/pages/Learnings.test.tsx src/__tests__/BellCard.test.tsx
```

Expected: all selected tests pass.

- [ ] **Step 3: Run type/build checks**

Run:

```bash
cd frontend && npm run build
```

Expected: build exits 0.

- [ ] **Step 4: Manual API smoke**

Start backend using the repo's normal local command. Then run:

```bash
curl -s -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/learnings
```

Expected: `[]` for a user with no learnings, or a JSON list of active learnings.

- [ ] **Step 5: Manual browser smoke**

Start frontend and backend. In the browser:

1. Open `/learnings`.
2. Create a learning.
3. Confirm the card appears.
4. Create evidence through the API or suggestion approval.
5. Confirm `Followed`, `Drifted`, and `Noticed` counts render correctly.
6. Open the bell dropdown with a `learning` or `learning_evidence` suggestion and confirm the details are readable.

- [ ] **Step 6: Final commit for verification fixes**

If Step 1-5 required fixes, stage the exact files changed by those fixes and commit them:

```bash
git add frontend/src/pages/Learnings.tsx frontend/src/components/BellCard.tsx backend/app/domains/learnings/service.py
git commit -m "fix: polish reflect learnings integration"
```

If no fixes were needed, do not create an empty commit.

---

## Self-Review

Spec coverage:

- `Reflect -> Learnings` nav item: Task 4.
- Learning list and detail panel: Task 4.
- Followed, drifted, noticed evidence: Task 1 and Task 4.
- Manual create/archive: Task 1 and Task 4.
- Journal extraction suggestions: Task 2.
- Suggestion approval materialization: Task 2.
- Planner read-only context: Task 3.
- Bell review details: Task 5.

Deliberate skips:

- No separate limiting-belief table.
- No confidence scoring.
- No auto-materialization from journal.
- No planner enforcement.
- No charting or analytics.
