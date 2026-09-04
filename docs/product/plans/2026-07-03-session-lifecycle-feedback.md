# Session Lifecycle & Per-Session Feedback Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give a focus/task planner block a real lifecycle (`planned → done | missed | cancelled`) and a per-session reflection model (focus rating, work rating, optional note that feeds a Learning), so that every resolved session carries an outcome and optionally a subjective read.

**Architecture:** Add `done`/`missed` statuses to `TimeBlock` and a new `SessionFeedback` table in the planner domain (feedback is *about* a planner block). New planner service functions flip status; a new `/api/planner/sessions/{block_id}/feedback` resource does CRUD on reflection; a reusable AI extractor (mirroring `goal_nudge_composer`) turns the note into a `Learning` + `LearningEvidence` via the existing learnings domain. An APScheduler hourly job auto-misses stale planned blocks. The day read is enriched with status + feedback per block. Frontend gets a status cue on `GridBlock` and a reusable `SessionFeedbackForm` component (wiring deferred to Pieces 3 & 4).

**Tech Stack:** FastAPI, SQLAlchemy async, Pydantic, Alembic, React 19, TypeScript, TanStack Query, Tailwind CSS v4, Vitest, pytest.

---

## File Structure

- Create: `backend/alembic/versions/2026_07_03_session_lifecycle_feedback.py`
- Modify: `backend/app/domains/planner/models.py` (add statuses literal + `SessionFeedback` model + relationship)
- Modify: `backend/app/domains/planner/schemas.py` (extend `TimeBlockOut.status`, add feedback + feedback-payload schemas)
- Modify: `backend/app/domains/planner/service.py` (`mark_session_done`, `mark_session_missed`, `sweep_auto_missed`, feedback CRUD helpers, relax `list_slots_for_day` status filter)
- Modify: `backend/app/domains/planner/compute_day.py` (enrich blocks with feedback)
- Modify: `backend/app/domains/planner/router.py` (session lifecycle + feedback endpoints)
- Create: `backend/app/ai/feedback_learning_extractor.py` (LLM extraction, mirrors `goal_nudge_composer`)
- Modify: `backend/app/ai/prompts.py` (add `feedback_learning_prompt`)
- Modify: `backend/app/core/scheduler.py` (register `_auto_miss_sweep_job`)
- Create: `backend/tests/domains/test_session_lifecycle.py` (status transitions + preconditions)
- Create: `backend/tests/domains/test_session_feedback_router.py` (feedback CRUD + unique + precondition)
- Create: `backend/tests/ai/test_feedback_learning_extractor.py` (LLM extraction, FakeLLM pattern)
- Create: `backend/tests/domains/test_auto_miss_sweep.py` (scheduler job + grace window)
- Modify: `frontend/src/types/api.ts` (extend `TimeBlockOut.status`, add `SessionFeedback*` types)
- Modify: `frontend/src/components/GridBlock.tsx` (status visual cue)
- Create: `frontend/src/components/SessionFeedbackForm.tsx`
- Create: `frontend/src/api/sessionFeedback.ts`
- Create: `frontend/src/__tests__/components/SessionFeedbackForm.test.tsx`
- Create: `frontend/src/__tests__/components/GridBlockStatus.test.tsx`

---

### Task 1: Alembic migration — extend TimeBlock status + create session_feedback table

**Files:**
- Create: `backend/alembic/versions/2026_07_03_session_lifecycle_feedback.py`

**Context:** The current `time_blocks.status` column is `String(50)` with no DB-level CHECK constraint (integrity is enforced only at the Pydantic layer). `SessionFeedback` mirrors the column conventions of `learnings` / `learning_evidence`. Alembic head is `reflect_learnings_20260701`. SQLite alters require `batch_alter_table`.

- [ ] **Step 1: Generate the empty migration**

```bash
cd backend && uv run alembic revision -m "session lifecycle and feedback"
```

- [ ] **Step 2: Replace the generated file body with the full migration**

Overwrite `backend/alembic/versions/2026_07_03_session_lifecycle_feedback.py` (rename to match the date slug; keep the `revision`/`down_revision` the generator produced). Set:

```python
"""session lifecycle and feedback

Revision ID: session_lifecycle_20260703
Revises: reflect_learnings_20260701
Create Date: 2026-07-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "session_lifecycle_20260703"
down_revision: str | Sequence[str] | None = "reflect_learnings_20260701"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Add a CHECK constraint to time_blocks.status covering the new lifecycle.
    with op.batch_alter_table("time_blocks") as batch_op:
        batch_op.create_check_constraint(
            "ck_time_blocks_status",
            "status IN ('planned', 'done', 'missed', 'cancelled')",
        )

    op.create_table(
        "session_feedback",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "time_block_id",
            sa.String(36),
            sa.ForeignKey("time_blocks.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("focus_rating", sa.Integer(), nullable=False),
        sa.Column("work_rating", sa.Integer(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("learning_id", sa.String(36), sa.ForeignKey("learnings.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("focus_rating BETWEEN 1 AND 5", name="ck_session_feedback_focus"),
        sa.CheckConstraint("work_rating BETWEEN 1 AND 5", name="ck_session_feedback_work"),
    )
    op.create_index(
        "ix_session_feedback_user", "session_feedback", ["user_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_session_feedback_user", table_name="session_feedback")
    op.drop_table("session_feedback")

    with op.batch_alter_table("time_blocks") as batch_op:
        batch_op.drop_constraint("ck_time_blocks_status", type_="check")
```

- [ ] **Step 3: Apply the migration and verify**

```bash
cd backend && uv run alembic upgrade head
cd backend && uv run alembic current
```

- [ ] **Step 4: Commit**

```bash
git add backend/alembic/versions/2026_07_03_session_lifecycle_feedback.py && git commit -m "Add session lifecycle status + session_feedback migration"
```

---

### Task 2: Backend models — SessionFeedback + TimeBlock relationship

**Files:**
- Modify: `backend/app/domains/planner/models.py`

- [ ] **Step 1: Add the SessionFeedback model and a status Literal at the top of the module**

In `backend/app/domains/planner/models.py`, add near the existing `LifeArea` literal:

```python
SessionStatus = Literal["planned", "done", "missed", "cancelled"]
```

Append after the `TimeBlock` class:

```python
class SessionFeedback(Base):
    __tablename__ = "session_feedback"
    __table_args__ = (
        Index("ix_session_feedback_user", "user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    time_block_id: Mapped[str] = mapped_column(
        ForeignKey("time_blocks.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    focus_rating: Mapped[int] = mapped_column(nullable=False)
    work_rating: Mapped[int] = mapped_column(nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    learning_id: Mapped[str | None] = mapped_column(
        ForeignKey("learnings.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
```

Add a relationship on `TimeBlock` (so `compute_day` can read it eagerly) — inside the `TimeBlock` class body:

```python
    feedback: Mapped["SessionFeedback | None"] = relationship(
        back_populates="time_block", uselist=False, lazy="selectin", cascade="all, delete-orphan"
    )
```

And on `SessionFeedback`:

```python
    time_block: Mapped["TimeBlock"] = relationship(back_populates="feedback")
```

- [ ] **Step 2: Run an import smoke test**

```bash
cd backend && uv run python -c "from app.domains.planner.models import SessionFeedback, TimeBlock; print(TimeBlock.__tablename__, SessionFeedback.__tablename__)"
```

- [ ] **Step 3: Lint**

```bash
cd backend && uv run ruff check app/domains/planner/models.py && uv run ruff format app/domains/planner/models.py
```

- [ ] **Step 4: Commit**

```bash
git add backend/app/domains/planner/models.py && git commit -m "Add SessionFeedback model and TimeBlock relationship"
```

---

### Task 3: Backend schemas — feedback + lifecycle

**Files:**
- Modify: `backend/app/domains/planner/schemas.py`

- [ ] **Step 1: Extend `TimeBlockOut.status` and add feedback schemas**

In `backend/app/domains/planner/schemas.py`:

Change the `TimeBlockOut.status` literal from `Literal["planned", "cancelled"]` to:

```python
    status: Literal["planned", "done", "missed", "cancelled"]
```

Add `feedback` to `TimeBlockOut` (nullable — most blocks have no reflection):

```python
    feedback: "SessionFeedbackOut | None" = None
```

Add a `SessionStatus` type alias near the top:

```python
SessionStatus = Literal["planned", "done", "missed", "cancelled"]
```

Append the feedback schemas:

```python
class SessionFeedbackOut(BaseModel):
    id: str
    time_block_id: str
    focus_rating: int
    work_rating: int
    note: str | None
    learning_id: str | None

    model_config = ConfigDict(from_attributes=True)


class SessionFeedbackCreate(BaseModel):
    focus_rating: int = Field(ge=1, le=5)
    work_rating: int = Field(ge=1, le=5)
    note: str | None = Field(default=None, max_length=4000)


class SessionFeedbackUpdate(BaseModel):
    focus_rating: int | None = Field(default=None, ge=1, le=5)
    work_rating: int | None = Field(default=None, ge=1, le=5)
    note: str | None = Field(default=None, max_length=4000)
```

Update `model_config` on `TimeBlockOut` to rebuild forward refs — append at module bottom:

```python
TimeBlockOut.model_rebuild()
```

- [ ] **Step 2: Run a schema validation smoke**

```bash
cd backend && uv run python -c "from app.domains.planner.schemas import SessionFeedbackCreate, TimeBlockOut; print(TimeBlockOut.model_fields['status'].annotation, SessionFeedbackCreate(focus_rating=5, work_rating=4))"
```

- [ ] **Step 3: Lint**

```bash
cd backend && uv run ruff check app/domains/planner/schemas.py && uv run ruff format app/domains/planner/schemas.py
```

- [ ] **Step 4: Commit**

```bash
git add backend/app/domains/planner/schemas.py && git commit -m "Add session feedback schemas and extend TimeBlockOut status + feedback"
```

---

### Task 4: Backend service — mark_session_done / mark_session_missed + tests

**Files:**
- Modify: `backend/app/domains/planner/service.py`
- Create: `backend/tests/domains/test_session_lifecycle.py`

**Interface:** `mark_session_done(db, user_id, block)` and `mark_session_missed(db, user_id, block)` set status to `done`/`missed` respectively, allowed **only from `planned`**. They take an already-loaded `TimeBlock` (mirroring `cancel_slot`).

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/domains/test_session_lifecycle.py`:

```python
import pytest

from app.domains.planner.models import TimeBlock
from app.domains.planner.service import mark_session_done, mark_session_missed


async def _block(db, user, *, status="planned", block_type="focus"):
    b = TimeBlock(
        user_id=user.id,
        title="Deep work",
        block_type=block_type,
        source="manual",
        starts_at="2026-07-03T09:00:00",
        ends_at="2026-07-03T10:00:00",
        status=status,
    )
    db.add(b)
    await db.flush()
    return b


@pytest.mark.asyncio
async def test_mark_session_done_sets_status(db, sample_user):
    b = await _block(db, sample_user)
    out = await mark_session_done(db, sample_user.id, b)
    assert out.status == "done"


@pytest.mark.asyncio
async def test_mark_session_missed_sets_status(db, sample_user):
    b = await _block(db, sample_user)
    out = await mark_session_missed(db, sample_user.id, b)
    assert out.status == "missed"


@pytest.mark.asyncio
async def test_mark_done_rejects_non_planned(db, sample_user):
    b = await _block(db, sample_user, status="done")
    with pytest.raises(ValueError):
        await mark_session_done(db, sample_user.id, b)


@pytest.mark.asyncio
async def test_mark_missed_rejects_cancelled(db, sample_user):
    b = await _block(db, sample_user, status="cancelled")
    with pytest.raises(ValueError):
        await mark_session_missed(db, sample_user.id, b)
```

- [ ] **Step 2: Run to confirm failure (functions not defined)**

```bash
cd backend && uv run pytest tests/domains/test_session_lifecycle.py -v
```

Expect `ImportError`.

- [ ] **Step 3: Implement the functions**

Append to `backend/app/domains/planner/service.py`:

```python
def _assert_planned(block: TimeBlock, target: str) -> None:
    if block.status != "planned":
        raise ValueError(
            f"Cannot mark a {block.status} block as {target}; only planned blocks can transition."
        )


async def mark_session_done(db: AsyncSession, user_id: str, block: TimeBlock) -> TimeBlock:
    """Flip a planned focus/task block to done (one-way out of planned)."""
    _assert_planned(block, "done")
    block.status = "done"
    await db.flush()
    await db.refresh(block)
    logger.info("Session marked done id=%s user=%s", block.id, user_id)
    return block


async def mark_session_missed(db: AsyncSession, user_id: str, block: TimeBlock) -> TimeBlock:
    """Flip a planned focus/task block to missed (one-way out of planned)."""
    _assert_planned(block, "missed")
    block.status = "missed"
    await db.flush()
    await db.refresh(block)
    logger.info("Session marked missed id=%s user=%s", block.id, user_id)
    return block
```

- [ ] **Step 4: Run to confirm pass**

```bash
cd backend && uv run pytest tests/domains/test_session_lifecycle.py -v
```

- [ ] **Step 5: Lint**

```bash
cd backend && uv run ruff check app/domains/planner/service.py && uv run ruff format app/domains/planner/service.py
```

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/planner/service.py backend/tests/domains/test_session_lifecycle.py && git commit -m "Add mark_session_done / mark_session_missed service functions"
```

---

### Task 5: Backend service — feedback CRUD helpers

**Files:**
- Modify: `backend/app/domains/planner/service.py`

**Interface:**
- `get_session_feedback(db, user_id, block_id) -> SessionFeedback | None`
- `create_session_feedback(db, user_id, block, focus_rating, work_rating, note) -> SessionFeedback`
- `update_session_feedback(db, feedback, *, focus_rating, work_rating, note) -> SessionFeedback`
- `delete_session_feedback(db, feedback) -> None`
- `assert_block_accepts_feedback(block)` — block must be `focus`/`task` AND status in `(done, missed)`.

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/domains/test_session_lifecycle.py`:

```python
import pytest

from app.domains.planner.models import TimeBlock
from app.domains.planner.schemas import SessionFeedbackCreate
from app.domains.planner.service import (
    assert_block_accepts_feedback,
    create_session_feedback,
    delete_session_feedback,
    get_session_feedback,
    update_session_feedback,
)


@pytest.mark.asyncio
async def test_create_feedback_persists_ratings(db, sample_user):
    b = await _block(db, sample_user, status="done")
    fb = await create_session_feedback(
        db, sample_user.id, b, focus_rating=4, work_rating=5, note="flowed"
    )
    assert fb.focus_rating == 4 and fb.work_rating == 5
    assert fb.time_block_id == b.id
    fetched = await get_session_feedback(db, sample_user.id, b.id)
    assert fetched is not None and fetched.id == fb.id


@pytest.mark.asyncio
async def test_create_feedback_rejects_planned_block(db, sample_user):
    b = await _block(db, sample_user, status="planned")
    with pytest.raises(ValueError):
        assert_block_accepts_feedback(b)


@pytest.mark.asyncio
async def test_create_feedback_rejects_break_block(db, sample_user):
    b = await _block(db, sample_user, status="done", block_type="break")
    with pytest.raises(ValueError):
        assert_block_accepts_feedback(b)


@pytest.mark.asyncio
async def test_update_feedback_changes_note(db, sample_user):
    b = await _block(db, sample_user, status="missed")
    fb = await create_session_feedback(db, sample_user.id, b, 3, 2, "old")
    updated = await update_session_feedback(db, fb, focus_rating=None, work_rating=None, note="new")
    assert updated.note == "new"
    assert updated.focus_rating == 3  # unchanged


@pytest.mark.asyncio
async def test_delete_feedback_keeps_block_outcome(db, sample_user):
    b = await _block(db, sample_user, status="done")
    fb = await create_session_feedback(db, sample_user.id, b, 5, 5, None)
    await delete_session_feedback(db, fb)
    await db.flush()
    assert b.status == "done"
    assert await get_session_feedback(db, sample_user.id, b.id) is None
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd backend && uv run pytest tests/domains/test_session_lifecycle.py -v
```

- [ ] **Step 3: Implement**

In `backend/app/domains/planner/service.py`, update the imports block at top:

```python
from app.domains.planner.models import SessionFeedback, TimeBlock, time_block_tasks
```

Append the helpers:

```python
_FEEDBACK_BLOCK_TYPES = ("focus", "task")
_FEEDBACK_STATUSES = ("done", "missed")


def assert_block_accepts_feedback(block: TimeBlock) -> None:
    """A block may carry feedback only if it is a focus/task and resolved (done/missed)."""
    if block.block_type not in _FEEDBACK_BLOCK_TYPES:
        raise ValueError(f"Feedback is only available on focus/task blocks, not {block.block_type}.")
    if block.status not in _FEEDBACK_STATUSES:
        raise ValueError(
            f"Feedback requires the session to be done or missed, not {block.status}."
        )


async def get_session_feedback(
    db: AsyncSession, user_id: str, block_id: str
) -> SessionFeedback | None:
    result = await db.execute(
        select(SessionFeedback).where(
            SessionFeedback.time_block_id == block_id,
            SessionFeedback.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def create_session_feedback(
    db: AsyncSession,
    user_id: str,
    block: TimeBlock,
    *,
    focus_rating: int,
    work_rating: int,
    note: str | None,
) -> SessionFeedback:
    assert_block_accepts_feedback(block)
    feedback = SessionFeedback(
        id=str(uuid.uuid4()),
        user_id=user_id,
        time_block_id=block.id,
        focus_rating=focus_rating,
        work_rating=work_rating,
        note=note,
    )
    db.add(feedback)
    await db.flush()
    await db.refresh(feedback)
    logger.info("Session feedback created block=%s user=%s", block.id, user_id)
    return feedback


async def update_session_feedback(
    db: AsyncSession,
    feedback: SessionFeedback,
    *,
    focus_rating: int | None,
    work_rating: int | None,
    note: str | None,
) -> SessionFeedback:
    if focus_rating is not None:
        feedback.focus_rating = focus_rating
    if work_rating is not None:
        feedback.work_rating = work_rating
    if note is not None:
        feedback.note = note
    await db.flush()
    await db.refresh(feedback)
    return feedback


async def delete_session_feedback(db: AsyncSession, feedback: SessionFeedback) -> None:
    await db.delete(feedback)
    await db.flush()
```

- [ ] **Step 4: Run to confirm pass**

```bash
cd backend && uv run pytest tests/domains/test_session_lifecycle.py -v
```

- [ ] **Step 5: Lint + commit**

```bash
cd backend && uv run ruff check app/domains/planner/service.py && uv run ruff format app/domains/planner/service.py
git add backend/app/domains/planner/service.py backend/tests/domains/test_session_lifecycle.py && git commit -m "Add session feedback CRUD service helpers"
```

---

### Task 6: Backend AI — feedback→Learning extractor + prompt

**Files:**
- Modify: `backend/app/ai/prompts.py`
- Create: `backend/app/ai/feedback_learning_extractor.py`
- Create: `backend/tests/ai/test_feedback_learning_extractor.py`

**Interface:** `FeedbackLearningExtractor.extract(block, feedback) -> LearningDraft | None`, where `LearningDraft` mirrors `LearningCreate` plus an `extracted: bool` flag. Polarity is derived locally from the two ratings (no LLM): `>= 4` → `followed`; `<= 2.5` → `drifted`; else `noticed`.

- [ ] **Step 1: Add the prompt**

Append to `backend/app/ai/prompts.py`:

```python
def feedback_learning_prompt(
    block: dict, feedback: dict
) -> tuple[str, str]:
    system = (
        f"{WITNESS_FRAMING}\n\n"
        "You extract ONE durable Learning from a post-session reflection note, "
        "reusing this schema: title, lesson, trigger_pattern, reframe, "
        "jarvis_reminder, tags. The lesson should be generalisable beyond this "
        "single session.\n\n"
        "If the note is empty, purely factual, or expresses nothing generalisable, "
        "set extracted=false and leave the other fields null/empty. Never invent a "
        "lesson from a vague mood alone.\n\n"
        'Return JSON: {"extracted": true|false, "title": str, "lesson": str, '
        '"trigger_pattern": str|null, "reframe": str|null, '
        '"jarvis_reminder": str|null, "tags": [str]}'
    )
    user = (
        "Session context:\n"
        f"{json.dumps(block, indent=2, default=str)}\n\n"
        "Reflection:\n"
        f"{json.dumps(feedback, indent=2, default=str)}"
    )
    return system, user
```

- [ ] **Step 2: Write the failing tests**

Create `backend/tests/ai/test_feedback_learning_extractor.py`:

```python
import pytest

from app.ai.feedback_learning_extractor import (
    FeedbackLearningExtractor,
    LearningDraft,
    derive_polarity,
)


class FakeLLM:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def complete(self, prompt, response_model=None, system_prompt=None):
        self.calls.append({"prompt": prompt, "system": system_prompt})
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def _block_dict():
    return {
        "title": "Deep work",
        "block_type": "focus",
        "effort_category": "deep_work",
        "starts_at": "2026-07-03T09:00:00",
    }


def _feedback_dict(note):
    return {"focus_rating": 4, "work_rating": 5, "note": note}


def test_polarity_high_ratings_followed():
    assert derive_polarity(5, 5) == "followed"
    assert derive_polarity(4, 4) == "followed"


def test_polarity_low_ratings_drifted():
    assert derive_polarity(2, 2) == "drifted"


def test_polarity_neutral_noticed():
    assert derive_polarity(3, 4) == "noticed"


async def test_extractor_returns_draft_when_llm_extracts():
    draft = LearningDraft(
        extracted=True,
        title="Pre-email mornings",
        lesson="Starting deep work before opening email yields noticeably deeper focus.",
        trigger_pattern="Checking email first",
        reframe="Open email at 11, not 9",
        jarvis_reminder=None,
        tags=["focus"],
    )
    llm = FakeLLM(draft)
    extractor = FeedbackLearningExtractor(llm)
    result = await extractor.extract(_block_dict(), _feedback_dict("flowed before email"))
    assert result is not None
    assert result.title == "Pre-email mornings"
    assert derive_polarity(4, 5) == "followed"


async def test_extractor_returns_none_when_not_extracted():
    llm = FakeLLM(LearningDraft(extracted=False, title="", lesson=""))
    extractor = FeedbackLearningExtractor(llm)
    result = await extractor.extract(_block_dict(), _feedback_dict("fine"))
    assert result is None


async def test_extractor_skips_empty_note():
    llm = FakeLLM(LearningDraft(extracted=True, title="x", lesson="y"))
    extractor = FeedbackLearningExtractor(llm)
    result = await extractor.extract(_block_dict(), _feedback_dict(None))
    assert result is None
    assert llm.calls == []
```

- [ ] **Step 3: Run to confirm failure**

```bash
cd backend && uv run pytest tests/ai/test_feedback_learning_extractor.py -v
```

- [ ] **Step 4: Implement the extractor**

Create `backend/app/ai/feedback_learning_extractor.py`:

```python
import logging

from pydantic import BaseModel

from app.ai.llm import LiteLLMClient
from app.ai.prompts import feedback_learning_prompt

logger = logging.getLogger(__name__)


def derive_polarity(focus_rating: int, work_rating: int) -> str:
    avg = (focus_rating + work_rating) / 2
    if avg >= 4:
        return "followed"
    if avg <= 2.5:
        return "drifted"
    return "noticed"


class LearningDraft(BaseModel):
    extracted: bool
    title: str = ""
    lesson: str = ""
    trigger_pattern: str | None = None
    reframe: str | None = None
    jarvis_reminder: str | None = None
    tags: list[str] = []


class FeedbackLearningExtractor:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def extract(self, block: dict, feedback: dict) -> LearningDraft | None:
        note = (feedback.get("note") or "").strip()
        if not note:
            return None
        system, user = feedback_learning_prompt(block, feedback)
        logger.info("Extracting learning from feedback note len=%d", len(note))
        try:
            draft = await self.llm.complete(
                user, response_model=LearningDraft, system_prompt=system
            )
        except Exception:
            logger.exception("Feedback→Learning extraction LLM call failed")
            return None
        if not draft.extracted or not draft.title.strip() or not draft.lesson.strip():
            return None
        return draft
```

- [ ] **Step 5: Run to confirm pass**

```bash
cd backend && uv run pytest tests/ai/test_feedback_learning_extractor.py -v
```

- [ ] **Step 6: Lint + commit**

```bash
cd backend && uv run ruff check app/ai/feedback_learning_extractor.py app/ai/prompts.py && uv run ruff format app/ai/feedback_learning_extractor.py app/ai/prompts.py
git add backend/app/ai/feedback_learning_extractor.py backend/app/ai/prompts.py backend/tests/ai/test_feedback_learning_extractor.py && git commit -m "Add feedback→Learning LLM extractor"
```

---

### Task 7: Backend service — wire extraction + persist Learning + tests

**Files:**
- Modify: `backend/app/domains/planner/service.py`

**Interface:** `extract_and_attach_learning(db, user_id, block, feedback, llm=None) -> str | None` — runs the extractor, persists a `Learning` via `create_learning`, sets `feedback.learning_id`, creates `LearningEvidence`. Returns the learning_id (or None). Accepts an injectable `llm` for testability.

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/domains/test_session_lifecycle.py`:

```python
from datetime import date
from unittest.mock import MagicMock

from app.ai.feedback_learning_extractor import LearningDraft
from app.domains.learnings.models import Learning, LearningEvidence
from app.domains.planner.service import extract_and_attach_learning


class _FakeLLM:
    def __init__(self, draft):
        self.draft = draft

    async def complete(self, prompt, response_model=None, system_prompt=None):
        return self.draft


@pytest.mark.asyncio
async def test_extract_attaches_learning_and_evidence(db, sample_user):
    b = await _block(db, sample_user, status="done")
    fb = await create_session_feedback(db, sample_user.id, b, 5, 5, "Email first ruined the flow")
    draft = LearningDraft(
        extracted=True,
        title="Email last",
        lesson="Deep work before email is markedly deeper.",
        trigger_pattern="Opening email at 9",
        reframe="Push email to 11",
        jarvis_reminder=None,
        tags=["focus"],
    )
    learning_id = await extract_and_attach_learning(
        db, sample_user.id, b, fb, llm=_FakeLLM(draft)
    )
    assert learning_id is not None
    await db.flush()
    assert fb.learning_id == learning_id
    learned = (
        await db.execute(
            select(Learning).where(Learning.id == learning_id, Learning.user_id == sample_user.id)
        )
    ).scalar_one()
    assert learned.title == "Email last"
    ev = (
        await db.execute(
            select(LearningEvidence).where(
                LearningEvidence.learning_id == learned.id,
                LearningEvidence.user_id == sample_user.id,
            )
        )
    ).scalar_one()
    assert ev.polarity == "followed"
    assert "Email first" in ev.summary


@pytest.mark.asyncio
async def test_extract_no_learning_when_draft_is_none(db, sample_user):
    b = await _block(db, sample_user, status="missed")
    fb = await create_session_feedback(db, sample_user.id, b, 2, 2, "nothing generalisable here")

    class _NoLLM:
        async def complete(self, *a, **kw):
            return LearningDraft(extracted=False, title="", lesson="")

    learning_id = await extract_and_attach_learning(db, sample_user.id, b, fb, llm=_NoLLM())
    assert learning_id is None
    assert fb.learning_id is None
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd backend && uv run pytest tests/domains/test_session_lifecycle.py -v
```

- [ ] **Step 3: Implement**

Append to `backend/app/domains/planner/service.py`:

```python
from datetime import date as _date

from app.ai.feedback_learning_extractor import FeedbackLearningExtractor, LearningDraft, derive_polarity
from app.domains.learnings.models import LearningEvidence
from app.domains.learnings.service import create_evidence, create_learning


async def extract_and_attach_learning(
    db: AsyncSession,
    user_id: str,
    block: TimeBlock,
    feedback: SessionFeedback,
    *,
    llm=None,
) -> str | None:
    """Run feedback→Learning extraction; persist + link if the LLM extracts one.

    Silent (returns None) if the note is empty or nothing is generalisable.
    """
    if llm is None:
        from app.ai.llm import LiteLLMClient
        from app.config import settings

        llm = LiteLLMClient(model=settings.simple_model, api_key=settings.llm_api_key)

    extractor = FeedbackLearningExtractor(llm)
    block_ctx = {
        "title": block.title,
        "block_type": block.block_type,
        "effort_category": block.effort_category,
        "starts_at": block.starts_at.isoformat() if block.starts_at else None,
    }
    feedback_ctx = {
        "focus_rating": feedback.focus_rating,
        "work_rating": feedback.work_rating,
        "note": feedback.note,
    }
    draft = await extractor.extract(block_ctx, feedback_ctx)
    if draft is None:
        return None

    learning = await create_learning(db, user_id, draft.model_dump(exclude={"extracted"}))
    feedback.learning_id = learning.id
    await db.flush()

    polarity = derive_polarity(feedback.focus_rating, feedback.work_rating)
    await create_evidence(
        db,
        user_id,
        learning.id,
        {
            "occurred_on": (block.starts_at.date() if block.starts_at else _date.today()),
            "polarity": polarity,
            "summary": (feedback.note or "Session reflection").strip()[:500],
            "quote": feedback.note,
        },
    )
    await db.flush()
    logger.info(
        "Feedback→Learning attached block=%s learning=%s polarity=%s",
        block.id,
        learning.id,
        polarity,
    )
    return learning.id
```

- [ ] **Step 4: Run to confirm pass**

```bash
cd backend && uv run pytest tests/domains/test_session_lifecycle.py -v
```

- [ ] **Step 5: Lint + commit**

```bash
cd backend && uv run ruff check app/domains/planner/service.py && uv run ruff format app/domains/planner/service.py
git add backend/app/domains/planner/service.py backend/tests/domains/test_session_lifecycle.py && git commit -m "Wire feedback→Learning extraction and persistence"
```

---

### Task 8: Backend router — session lifecycle + feedback CRUD endpoints + tests

**Files:**
- Modify: `backend/app/domains/planner/router.py`
- Create: `backend/tests/domains/test_session_feedback_router.py`

**Endpoints (mounted under existing `/api/planner` prefix):**
- `POST /api/planner/sessions/{block_id}/done`
- `POST /api/planner/sessions/{block_id}/missed`
- `POST /api/planner/sessions/{block_id}/feedback` (create; 409 on duplicate)
- `PATCH /api/planner/sessions/{block_id}/feedback` (edit; re-run extraction if note changed)
- `GET /api/planner/sessions/{block_id}/feedback` (404 if none)
- `DELETE /api/planner/sessions/{block_id}/feedback`

- [ ] **Step 1: Write the failing router tests**

Create `backend/tests/domains/test_session_feedback_router.py`:

```python
import pytest


async def _auth_and_block(client, db, *, status="planned", block_type="focus"):
    from app.core.models import User
    from app.domains.planner.models import TimeBlock

    from app.core.auth.service import hash_password
    u = User(email="sfb@e.com", password_hash=hash_password("pass123"), name="S")
    db.add(u)
    await db.flush()
    r = await client.post(
        "/api/auth/login",
        json={"email": "sfb@e.com", "password": "pass123"},
    )
    headers = {"Authorization": f"Bearer {r.json()['token']}"}
    b = TimeBlock(
        user_id=u.id,
        title="Focus",
        block_type=block_type,
        source="manual",
        starts_at="2026-07-03T09:00:00",
        ends_at="2026-07-03T10:00:00",
        status=status,
    )
    db.add(b)
    await db.flush()
    return headers, b.id


@pytest.mark.asyncio
async def test_post_done_marks_block(client, db):
    headers, block_id = await _auth_and_block(client, db)
    r = await client.post(f"/api/planner/sessions/{block_id}/done", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "done"


@pytest.mark.asyncio
async def test_post_done_rejects_already_done(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    r = await client.post(f"/api/planner/sessions/{block_id}/done", headers=headers)
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_post_feedback_creates(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    r = await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 4, "work_rating": 5, "note": "good"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["focus_rating"] == 4 and body["work_rating"] == 5


@pytest.mark.asyncio
async def test_post_feedback_rejects_planned_block(client, db):
    headers, block_id = await _auth_and_block(client, db, status="planned")
    r = await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 4, "work_rating": 5},
    )
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_post_feedback_twice_is_409(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    payload = {"focus_rating": 4, "work_rating": 5}
    r1 = await client.post(f"/api/planner/sessions/{block_id}/feedback", headers=headers, json=payload)
    assert r1.status_code == 200
    r2 = await client.post(f"/api/planner/sessions/{block_id}/feedback", headers=headers, json=payload)
    assert r2.status_code == 409


@pytest.mark.asyncio
async def test_get_feedback_returns_existing(client, db):
    headers, block_id = await _auth_and_block(client, db, status="missed")
    await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 2, "work_rating": 2},
    )
    r = await client.get(f"/api/planner/sessions/{block_id}/feedback", headers=headers)
    assert r.status_code == 200
    assert r.json()["focus_rating"] == 2


@pytest.mark.asyncio
async def test_get_feedback_404_when_absent(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    r = await client.get(f"/api/planner/sessions/{block_id}/feedback", headers=headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_patch_feedback_updates(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 3, "work_rating": 3},
    )
    r = await client.patch(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 5},
    )
    assert r.status_code == 200, r.text
    assert r.json()["focus_rating"] == 5


@pytest.mark.asyncio
async def test_delete_feedback_removes(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 5, "work_rating": 5},
    )
    r = await client.delete(f"/api/planner/sessions/{block_id}/feedback", headers=headers)
    assert r.status_code == 200
    r2 = await client.get(f"/api/planner/sessions/{block_id}/feedback", headers=headers)
    assert r2.status_code == 404


@pytest.mark.asyncio
async def test_post_feedback_invalid_rating(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    r = await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 9, "work_rating": 5},
    )
    assert r.status_code == 422
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd backend && uv run pytest tests/domains/test_session_feedback_router.py -v
```

- [ ] **Step 3: Implement the router endpoints**

In `backend/app/domains/planner/router.py`, update the schema/service imports:

```python
from app.domains.planner.schemas import (
    DayPlan,
    SessionFeedbackCreate,
    SessionFeedbackOut,
    SessionFeedbackUpdate,
    SlotCreateRequest,
    SlotUpdateRequest,
    TimeBlockOut,
)
from app.domains.planner.service import (
    cancel_slot,
    create_session_feedback,
    create_slot,
    delete_session_feedback,
    extract_and_attach_learning,
    get_session_feedback,
    get_slot,
    mark_session_done,
    mark_session_missed,
    update_session_feedback,
    update_slot,
)
```

Append the endpoints:

```python
# ---- Session lifecycle & feedback (Piece 2) ----


@router.post("/sessions/{block_id}/done", response_model=TimeBlockOut)
async def mark_done_route(
    block_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, current_user.id, block_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    try:
        updated = await mark_session_done(db, current_user.id, block)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return TimeBlockOut.model_validate(updated)


@router.post("/sessions/{block_id}/missed", response_model=TimeBlockOut)
async def mark_missed_route(
    block_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, current_user.id, block_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    try:
        updated = await mark_session_missed(db, current_user.id, block)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return TimeBlockOut.model_validate(updated)


def _resolve_feedback_block_or_raise(block):
    """Raise 409 with a domain message when a block can't accept feedback."""
    try:
        from app.domains.planner.service import assert_block_accepts_feedback

        assert_block_accepts_feedback(block)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e


@router.post("/sessions/{block_id}/feedback", response_model=SessionFeedbackOut)
async def create_feedback_route(
    block_id: str,
    req: SessionFeedbackCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    block = await get_slot(db, current_user.id, block_id)
    if not block:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found")
    existing = await get_session_feedback(db, current_user.id, block.id)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Feedback already exists for this session. Use PATCH to edit.",
        )
    _resolve_feedback_block_or_raise(block)
    feedback = await create_session_feedback(
        db,
        current_user.id,
        block,
        focus_rating=req.focus_rating,
        work_rating=req.work_rating,
        note=req.note,
    )
    await db.commit()
    try:
        await extract_and_attach_learning(db, current_user.id, block, feedback)
        await db.commit()
    except Exception:
        logger.exception("Feedback→Learning extraction failed block=%s", block.id)
    return SessionFeedbackOut.model_validate(feedback)


@router.patch("/sessions/{block_id}/feedback", response_model=SessionFeedbackOut)
async def update_feedback_route(
    block_id: str,
    req: SessionFeedbackUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    feedback = await get_session_feedback(db, current_user.id, block_id)
    if feedback is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback not found")
    note_changed = req.note is not None and req.note != feedback.note
    block = await get_slot(db, current_user.id, block_id)
    updated = await update_session_feedback(
        db,
        feedback,
        focus_rating=req.focus_rating,
        work_rating=req.work_rating,
        note=req.note,
    )
    await db.commit()
    if note_changed and block is not None:
        try:
            await extract_and_attach_learning(db, current_user.id, block, updated)
            await db.commit()
        except Exception:
            logger.exception("Feedback→Learning re-extraction failed block=%s", block_id)
    return SessionFeedbackOut.model_validate(updated)


@router.get("/sessions/{block_id}/feedback", response_model=SessionFeedbackOut)
async def get_feedback_route(
    block_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    feedback = await get_session_feedback(db, current_user.id, block_id)
    if feedback is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback not found")
    return SessionFeedbackOut.model_validate(feedback)


@router.delete("/sessions/{block_id}/feedback")
async def delete_feedback_route(
    block_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    feedback = await get_session_feedback(db, current_user.id, block_id)
    if feedback is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback not found")
    await delete_session_feedback(db, feedback)
    await db.commit()
    return {"ok": True}
```

- [ ] **Step 4: Run to confirm pass**

```bash
cd backend && uv run pytest tests/domains/test_session_feedback_router.py -v
```

- [ ] **Step 5: Lint + commit**

```bash
cd backend && uv run ruff check app/domains/planner/router.py && uv run ruff format app/domains/planner/router.py
git add backend/app/domains/planner/router.py backend/tests/domains/test_session_feedback_router.py && git commit -m "Add session lifecycle + feedback CRUD endpoints"
```

---

### Task 9: Backend — enrich planner day-read with status + feedback

**Files:**
- Modify: `backend/app/domains/planner/service.py` (relax `list_slots_for_day` status filter)
- Modify: `backend/app/domains/planner/compute_day.py`
- Test: extend `backend/tests/domains/test_session_feedback_router.py`

**Important:** `list_slots_for_day` currently filters `TimeBlock.status == "planned"`. Resolved (`done`/`missed`) blocks must now appear in the day read (cancelled remains excluded).

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/domains/test_session_feedback_router.py`:

```python
@pytest.mark.asyncio
async def test_day_read_includes_resolved_block_and_feedback(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 4, "work_rating": 4, "note": "x"},
    )
    r = await client.get("/api/planner/day?date=2026-07-03", headers=headers)
    assert r.status_code == 200, r.text
    blocks = r.json()["scheduled_blocks"]
    matched = [b for b in blocks if b["id"] == block_id]
    assert matched, "resolved block must appear in day read"
    assert matched[0]["status"] == "done"
    assert matched[0]["feedback"] is not None
    assert matched[0]["feedback"]["focus_rating"] == 4
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd backend && uv run pytest tests/domains/test_session_feedback_router.py::test_day_read_includes_resolved_block_and_feedback -v
```

- [ ] **Step 3: Relax the status filter in `list_slots_for_day`**

In `backend/app/domains/planner/service.py`, change the `TimeBlock.status == "planned"` predicate inside `list_slots_for_day` to:

```python
            TimeBlock.status.in_(["planned", "done", "missed"]),
```

- [ ] **Step 4: Confirm `compute_day` passes feedback through**

`compute_day` already builds `TimeBlockOut.model_validate(block)`. Since `SessionFeedback` is loaded via `lazy="selectin"` on `TimeBlock.feedback` and `TimeBlockOut` now has a `feedback` field, validation populates it automatically. If validation raises, set the field explicitly after validation.

- [ ] **Step 5: Run to confirm pass**

```bash
cd backend && uv run pytest tests/domains/test_session_feedback_router.py -v
```

- [ ] **Step 6: Lint + commit**

```bash
cd backend && uv run ruff check app/domains/planner && uv run ruff format app/domains/planner
git add backend/app/domains/planner/service.py backend/app/domains/planner/compute_day.py backend/tests/domains/test_session_feedback_router.py && git commit -m "Enrich day read with resolved status and feedback"
```

---

### Task 10: Backend — auto-miss sweep APScheduler job

**Files:**
- Modify: `backend/app/core/scheduler.py`
- Create: `backend/tests/domains/test_auto_miss_sweep.py`

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/domains/test_auto_miss_sweep.py`:

```python
from datetime import datetime, timedelta

import pytest

from app.domains.planner.models import TimeBlock
from app.domains.planner.service import sweep_auto_missed


async def _block(db, user, *, starts_at, ends_at, status="planned", block_type="focus"):
    b = TimeBlock(
        user_id=user.id,
        title="x",
        block_type=block_type,
        source="manual",
        starts_at=starts_at,
        ends_at=ends_at,
        status=status,
    )
    db.add(b)
    await db.flush()
    return b


@pytest.mark.asyncio
async def test_sweep_flips_stale_planned_to_missed(db, sample_user):
    now = datetime(2026, 7, 3, 12, 0, 0)
    b = await _block(
        db,
        sample_user,
        starts_at=now - timedelta(hours=3),
        ends_at=now - timedelta(hours=2),
    )
    flipped = await sweep_auto_missed(db, now=now)
    assert b.status == "missed"
    assert flipped == 1


@pytest.mark.asyncio
async def test_sweep_respects_grace_window(db, sample_user):
    now = datetime(2026, 7, 3, 12, 0, 0)
    b = await _block(
        db,
        sample_user,
        starts_at=now - timedelta(hours=2, minutes=30),
        ends_at=now - timedelta(minutes=60),
    )
    flipped = await sweep_auto_missed(db, now=now)
    assert b.status == "planned"
    assert flipped == 0


@pytest.mark.asyncio
async def test_sweep_ignores_break_blocks(db, sample_user):
    now = datetime(2026, 7, 3, 12, 0, 0)
    b = await _block(
        db,
        sample_user,
        starts_at=now - timedelta(hours=3),
        ends_at=now - timedelta(hours=2),
        block_type="break",
    )
    flipped = await sweep_auto_missed(db, now=now)
    assert b.status == "planned"
    assert flipped == 0


@pytest.mark.asyncio
async def test_sweep_ignores_already_resolved(db, sample_user):
    now = datetime(2026, 7, 3, 12, 0, 0)
    b = await _block(
        db,
        sample_user,
        starts_at=now - timedelta(hours=3),
        ends_at=now - timedelta(hours=2),
        status="done",
    )
    flipped = await sweep_auto_missed(db, now=now)
    assert b.status == "done"
    assert flipped == 0
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd backend && uv run pytest tests/domains/test_auto_miss_sweep.py -v
```

- [ ] **Step 3: Implement `sweep_auto_missed`**

Append to `backend/app/domains/planner/service.py`:

```python
AUTO_MISS_GRACE_MINUTES = 90
_AUTO_MISSABLE_TYPES = ("focus", "task")


async def sweep_auto_missed(
    db: AsyncSession, *, now: datetime | None = None, grace_minutes: int = AUTO_MISS_GRACE_MINUTES
) -> int:
    """Flip stale planned focus/task blocks to missed. Returns the count flipped."""
    if now is None:
        now = datetime.now()
    cutoff = now - timedelta(minutes=grace_minutes)
    result = await db.execute(
        select(TimeBlock).where(
            TimeBlock.status == "planned",
            TimeBlock.block_type.in_(_AUTO_MISSABLE_TYPES),
            TimeBlock.ends_at < cutoff,
        )
    )
    blocks = list(result.scalars().all())
    for block in blocks:
        block.status = "missed"
    if blocks:
        await db.flush()
    logger.info("Auto-miss sweep flipped %d blocks (cutoff=%s)", len(blocks), cutoff.isoformat())
    return len(blocks)
```

Add `timedelta` to the existing `from datetime import datetime` import.

- [ ] **Step 4: Run to confirm pass**

```bash
cd backend && uv run pytest tests/domains/test_auto_miss_sweep.py -v
```

- [ ] **Step 5: Register the hourly job**

In `backend/app/core/scheduler.py`, add:

```python
async def _auto_miss_sweep_job() -> None:
    """Hourly auto-miss sweep."""
    try:
        from app.core.db import async_session
        from app.domains.planner.service import sweep_auto_missed

        async with async_session() as db:
            await sweep_auto_missed(db)
            await db.commit()
    except Exception:
        logger.exception("Auto-miss sweep job failed")
```

In `register_jobs`, add:

```python
    scheduler.add_job(
        _auto_miss_sweep_job,
        trigger=CronTrigger.from_crontab("5 * * * *"),
        id="auto_miss_sweep",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
```

- [ ] **Step 6: Run full suite + lint + commit**

```bash
cd backend && uv run pytest tests/domains/test_auto_miss_sweep.py tests/domains/test_session_lifecycle.py tests/domains/test_session_feedback_router.py tests/ai/test_feedback_learning_extractor.py -v
cd backend && uv run ruff check app/core/scheduler.py app/domains/planner/service.py && uv run ruff format app/core/scheduler.py app/domains/planner/service.py
git add backend/app/core/scheduler.py backend/app/domains/planner/service.py backend/tests/domains/test_auto_miss_sweep.py && git commit -m "Add hourly auto-miss sweep job"
```

---

### Task 11: Frontend types — extend status + add feedback types

**Files:**
- Modify: `frontend/src/types/api.ts`

- [ ] **Step 1: Extend `TimeBlockOut` and add feedback types**

In `frontend/src/types/api.ts`, change the `TimeBlockOut.status` field to:

```typescript
  status: "planned" | "done" | "missed" | "cancelled";
```

Add a `feedback` field to `TimeBlockOut`:

```typescript
  feedback?: SessionFeedbackOut | null;
```

Append the feedback types:

```typescript
export interface SessionFeedbackOut {
  id: string;
  time_block_id: string;
  focus_rating: number;
  work_rating: number;
  note: string | null;
  learning_id: string | null;
}

export interface SessionFeedbackCreate {
  focus_rating: number;
  work_rating: number;
  note?: string | null;
}

export interface SessionFeedbackUpdate {
  focus_rating?: number;
  work_rating?: number;
  note?: string | null;
}
```

- [ ] **Step 2: Typecheck + commit**

```bash
cd frontend && npm run lint
git add frontend/src/types/api.ts && git commit -m "Add session feedback frontend types"
```

---

### Task 12: Frontend API helper — session feedback

**Files:**
- Create: `frontend/src/api/sessionFeedback.ts`

- [ ] **Step 1: Implement the API helper**

Create `frontend/src/api/sessionFeedback.ts`:

```typescript
import type {
  SessionFeedbackCreate,
  SessionFeedbackOut,
  SessionFeedbackUpdate,
  PlannerTimeBlock,
} from "../types/api";
import api from "./client";

export async function markSessionDone(blockId: string): Promise<PlannerTimeBlock> {
  const res = await api.post<PlannerTimeBlock>(`/planner/sessions/${blockId}/done`);
  return res.data;
}

export async function markSessionMissed(blockId: string): Promise<PlannerTimeBlock> {
  const res = await api.post<PlannerTimeBlock>(`/planner/sessions/${blockId}/missed`);
  return res.data;
}

export async function createSessionFeedback(
  blockId: string,
  payload: SessionFeedbackCreate,
): Promise<SessionFeedbackOut> {
  const res = await api.post<SessionFeedbackOut>(
    `/planner/sessions/${blockId}/feedback`,
    payload,
  );
  return res.data;
}

export async function updateSessionFeedback(
  blockId: string,
  payload: SessionFeedbackUpdate,
): Promise<SessionFeedbackOut> {
  const res = await api.patch<SessionFeedbackOut>(
    `/planner/sessions/${blockId}/feedback`,
    payload,
  );
  return res.data;
}

export async function getSessionFeedback(
  blockId: string,
): Promise<SessionFeedbackOut> {
  const res = await api.get<SessionFeedbackOut>(`/planner/sessions/${blockId}/feedback`);
  return res.data;
}

export async function deleteSessionFeedback(blockId: string): Promise<void> {
  await api.delete(`/planner/sessions/${blockId}/feedback`);
}
```

- [ ] **Step 2: Lint + commit**

```bash
cd frontend && npm run lint
git add frontend/src/api/sessionFeedback.ts && git commit -m "Add session feedback API helper"
```

---

### Task 13: Frontend — GridBlock status visual cue

**Files:**
- Modify: `frontend/src/components/GridBlock.tsx`
- Create: `frontend/src/__tests__/components/GridBlockStatus.test.tsx`

- [ ] **Step 1: Write the failing test**

Create `frontend/src/__tests__/components/GridBlockStatus.test.tsx`:

```tsx
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { GridBlock } from "../../components/GridBlock";
import type { PlannerTimeBlock } from "../../types/api";

function makeBlock(status: PlannerTimeBlock["status"]): PlannerTimeBlock {
  return {
    id: "b1",
    title: "Deep work",
    starts_at: "2026-07-03T09:00:00",
    ends_at: "2026-07-03T10:00:00",
    block_type: "focus",
    source: "manual",
    status,
    life_area: "personal",
    effort_category: null,
    notes: null,
    feedback: null,
    tasks: [],
  } as PlannerTimeBlock;
}

describe("GridBlock status cue", () => {
  it("renders a checkmark for done", () => {
    render(<GridBlock block={makeBlock("done")} type="task" gridStartHour={8} />);
    expect(screen.getByLabelText(/done/i)).toBeInTheDocument();
  });

  it("applies strikethrough for missed", () => {
    render(<GridBlock block={makeBlock("missed")} type="task" gridStartHour={8} />);
    const title = screen.getByText("Deep work");
    expect(title.className).toMatch(/line-through/);
  });

  it("renders no cue for planned", () => {
    render(<GridBlock block={makeBlock("planned")} type="task" gridStartHour={8} />);
    expect(screen.queryByLabelText(/done/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/missed/i)).not.toBeInTheDocument();
  });
});
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd frontend && npm run test -- --run src/__tests__/components/GridBlockStatus.test.tsx
```

- [ ] **Step 3: Implement the status cue**

In `frontend/src/components/GridBlock.tsx`, compute status and apply title classes. Add inside the component body:

```tsx
  const status = isPlannerBlock(type)
    ? (block as PlannerTimeBlock).status
    : "planned";
  const isResolved = status === "done" || status === "missed" || status === "cancelled";
```

Add status badges inside the block's content row, and apply `line-through` + dimmed text for missed/done, `opacity-80` for resolved blocks. (See the spec's AC6 requirement that a glance tells resolved vs not.)

- [ ] **Step 4: Run to confirm pass**

```bash
cd frontend && npm run test -- --run src/__tests__/components/GridBlockStatus.test.tsx
```

- [ ] **Step 5: Lint + commit**

```bash
cd frontend && npm run lint
git add frontend/src/components/GridBlock.tsx frontend/src/__tests__/components/GridBlockStatus.test.tsx && git commit -m "Add resolved-status visual cue to GridBlock"
```

---

### Task 14: Frontend — SessionFeedbackForm component

**Files:**
- Create: `frontend/src/components/SessionFeedbackForm.tsx`
- Create: `frontend/src/__tests__/components/SessionFeedbackForm.test.tsx`

**Interface:** `<SessionFeedbackForm blockId onSaved? onClose? />`. Two 1–5 rating controls + optional note textarea. On submit calls `createSessionFeedback`. Wiring is deferred to Pieces 3 & 4.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/__tests__/components/SessionFeedbackForm.test.tsx`:

```tsx
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { SessionFeedbackForm } from "../../components/SessionFeedbackForm";

vi.mock("../../api/sessionFeedback", () => ({
  createSessionFeedback: vi.fn(async () => ({
    id: "f1",
    time_block_id: "b1",
    focus_rating: 4,
    work_rating: 5,
    note: "flowed",
    learning_id: null,
  })),
}));

describe("SessionFeedbackForm", () => {
  it("submits focus + work ratings and optional note", async () => {
    const onSaved = vi.fn();
    render(<SessionFeedbackForm blockId="b1" onSaved={onSaved} />);

    fireEvent.click(screen.getByLabelText(/focus quality.*4/i));
    fireEvent.click(screen.getByLabelText(/work done.*5/i));
    fireEvent.change(screen.getByPlaceholderText(/what could/i), {
      target: { value: "flowed" },
    });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));

    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(onSaved.mock.calls[0][0].focus_rating).toBe(4);
  });

  it("disables save until both ratings are picked", () => {
    render(<SessionFeedbackForm blockId="b1" />);
    expect(screen.getByRole("button", { name: /save/i })).toBeDisabled();
  });
});
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd frontend && npm run test -- --run src/__tests__/components/SessionFeedbackForm.test.tsx
```

- [ ] **Step 3: Implement the component**

Create `frontend/src/components/SessionFeedbackForm.tsx`:

```tsx
import { useState } from "react";
import { createSessionFeedback } from "../api/sessionFeedback";
import type { SessionFeedbackOut } from "../types/api";

interface Props {
  blockId: string;
  onSaved?: (feedback: SessionFeedbackOut) => void;
  onClose?: () => void;
}

const RATINGS = [1, 2, 3, 4, 5] as const;

function RatingRow({
  label,
  value,
  onChange,
}: {
  label: string;
  value: number | null;
  onChange: (v: number) => void;
}) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-xs text-text-muted">{label}</span>
      <div className="flex gap-1">
        {RATINGS.map((n) => (
          <button
            key={n}
            type="button"
            aria-label={`${label} ${n}`}
            onClick={() => onChange(n)}
            className={`h-7 w-7 rounded text-xs ${
              value === n
                ? "bg-accent-gold text-bg-card"
                : "bg-bg-chip text-text-muted"
            }`}
          >
            {n}
          </button>
        ))}
      </div>
    </div>
  );
}

export function SessionFeedbackForm({ blockId, onSaved, onClose }: Props) {
  const [focus, setFocus] = useState<number | null>(null);
  const [work, setWork] = useState<number | null>(null);
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canSubmit = focus !== null && work !== null && !saving;

  const handleSubmit = async () => {
    if (!canSubmit) return;
    setSaving(true);
    setError(null);
    try {
      const fb = await createSessionFeedback(blockId, {
        focus_rating: focus as number,
        work_rating: work as number,
        note: note.trim() || null,
      });
      onSaved?.(fb);
    } catch {
      setError("Could not save feedback. Try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex flex-col gap-3 p-3">
      <RatingRow label="Focus quality" value={focus} onChange={setFocus} />
      <RatingRow label="Work done" value={work} onChange={setWork} />
      <textarea
        className="min-h-[60px] rounded border border-bg-chip bg-bg-card p-2 text-sm"
        placeholder="What could have gone better? (optional)"
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      {error && <span className="text-xs text-accent-red">{error}</span>}
      <div className="flex justify-end gap-2">
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="rounded px-3 py-1 text-sm text-text-muted"
          >
            Cancel
          </button>
        )}
        <button
          type="button"
          disabled={!canSubmit}
          onClick={handleSubmit}
          className="rounded bg-accent-gold px-3 py-1 text-sm text-bg-card disabled:opacity-40"
        >
          Save
        </button>
      </div>
    </div>
  );
}
```

- [ ] **Step 4: Run to confirm pass**

```bash
cd frontend && npm run test -- --run src/__tests__/components/SessionFeedbackForm.test.tsx
```

- [ ] **Step 5: Lint + commit**

```bash
cd frontend && npm run lint
git add frontend/src/components/SessionFeedbackForm.tsx frontend/src/__tests__/components/SessionFeedbackForm.test.tsx && git commit -m "Add reusable SessionFeedbackForm component"
```

---

### Task 15: Full lint + test gates

- [ ] **Step 1: Backend full test gate**

```bash
cd backend && uv run pytest tests/domains/test_session_lifecycle.py tests/domains/test_session_feedback_router.py tests/domains/test_auto_miss_sweep.py tests/ai/test_feedback_learning_extractor.py tests/test_day_planner.py -v
cd backend && uv run ruff check . && uv run ruff format .
```

- [ ] **Step 2: Frontend full gate**

```bash
cd frontend && npm run test -- --run src/__tests__/components/GridBlockStatus.test.tsx src/__tests__/components/SessionFeedbackForm.test.tsx
cd frontend && npm run lint
```

- [ ] **Step 3: Final commit if format changed anything**

```bash
git add -A && git commit -m "Lint gates: session lifecycle & feedback" --allow-empty
```

---

## Notes for the implementer

- **`list_slots_for_day` change is load-bearing.** It currently hard-filters `status == "planned"`. Task 9 relaxes it to `in ("planned", "done", "missed")`. Without this, resolved blocks vanish from the grid.
- **No `in_progress` state anywhere.** "Is this session live?" is derived: `status == "planned" and starts_at <= now < ends_at`.
- **Extraction runs after the feedback commit, in-band.** Failures are swallowed so a failed LLM call never blocks the feedback.
- **Polarity is derived locally, not by the LLM.** `derive_polarity(focus, work)`: `>=4 → followed`, `<=2.5 → drifted`, else `noticed`.
- **`SessionFeedback.time_block_id` is unique.** The router enforces 409 on duplicate POST; the unique constraint is the backstop.
- **Frontend wiring is deliberately omitted.** `SessionFeedbackForm` exists and is tested, but where it appears is Pieces 3 & 4.
- **Auto-miss grace is 90 minutes.** The job runs hourly at minute 5.
