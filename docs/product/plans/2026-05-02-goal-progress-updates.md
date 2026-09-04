# Goal Progress Updates — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Capture goal progress sentiment from journal entries (e.g. "Made lovely progress on Jarvis today") as structured `GoalProgress` records instead of misclassifying them as tasks.

**Architecture:** Add a `GoalProgress` model to the goals domain that stores per-entry, per-goal progress notes with sentiment. Update the AI extraction prompt to emit `"goal_progress"` items, add a materializer in the suggestions service, and wire the data into narration's `_build_tending` and weekly summaries so downstream consumers can surface momentum.

**Tech Stack:** Python, FastAPI, SQLAlchemy, Alembic, Pydantic, pytest

---

### Task 1: GoalProgress Model + Migration

**Files:**
- Modify: `backend/app/domains/goals/models.py`
- Modify: `backend/tests/conftest.py` (add import for test table creation)
- Create: `backend/alembic/versions/<auto>_add_goal_progress.py` (via autogenerate)

- [ ] **Step 1: Add GoalProgress model**

In `backend/app/domains/goals/models.py`, add below the existing `Goal` class:

```python
class GoalProgress(Base):
    __tablename__ = "goal_progress"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    goal_id: Mapped[str] = mapped_column(ForeignKey("goals.id"), nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    sentiment: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="confirmed")
    date: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
```

Add `Integer` to the sqlalchemy imports at the top of the file:
```python
from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, String, Text, func
```

- [ ] **Step 2: Register model in test conftest**

In `backend/tests/conftest.py`, add this import alongside the other domain model imports:

```python
import app.domains.goals.models  # noqa: F401  — already exists, but verify GoalProgress is picked up
```

This import already exists at line 13. Since `GoalProgress` is in the same file as `Goal`, it will be auto-discovered. No change needed — just verify.

- [ ] **Step 3: Generate alembic migration**

```bash
cd backend && source venv/bin/activate && alembic revision --autogenerate -m "add goal_progress table"
```

Expected: A new migration file in `backend/alembic/versions/` with `create_table('goal_progress', ...)`.

- [ ] **Step 4: Run migration**

```bash
cd backend && alembic upgrade head
```

Expected: `goal_progress` table created in dev database.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/goals/models.py backend/alembic/versions/*goal_progress*
git commit -m "feat: add GoalProgress model for tracking goal sentiment from journal entries"
```

---

### Task 2: Goal Progress Service + Router

**Files:**
- Create: `backend/app/domains/goals/progress_service.py`
- Modify: `backend/app/domains/goals/schemas.py`
- Modify: `backend/app/domains/goals/router.py`
- Create: `backend/tests/domains/test_goal_progress.py`

- [ ] **Step 1: Write the failing test for list/create**

Create `backend/tests/domains/test_goal_progress.py`:

```python
import pytest


@pytest.fixture
async def auth_and_goal(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    goal_res = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Build Jarvis", "category": "projects"},
    )
    return headers, goal_res.json()["id"]


async def test_list_progress_empty(client, auth_and_goal):
    headers, goal_id = auth_and_goal
    res = await client.get(f"/api/goals/{goal_id}/progress", headers=headers)
    assert res.status_code == 200
    assert res.json() == []


async def test_create_progress(client, auth_and_goal):
    headers, goal_id = auth_and_goal
    res = await client.post(
        f"/api/goals/{goal_id}/progress",
        headers=headers,
        json={"note": "Made lovely progress today", "sentiment": 5, "date": "2026-05-02"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["note"] == "Made lovely progress today"
    assert data["sentiment"] == 5
    assert data["goal_id"] == goal_id


async def test_list_progress_returns_entries(client, auth_and_goal):
    headers, goal_id = auth_and_goal
    await client.post(
        f"/api/goals/{goal_id}/progress",
        headers=headers,
        json={"note": "Good day", "sentiment": 4, "date": "2026-05-01"},
    )
    await client.post(
        f"/api/goals/{goal_id}/progress",
        headers=headers,
        json={"note": "Great day", "sentiment": 5, "date": "2026-05-02"},
    )
    res = await client.get(f"/api/goals/{goal_id}/progress", headers=headers)
    assert res.status_code == 200
    assert len(res.json()) == 2


async def test_progress_user_scoped(client):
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

    g1 = await client.post("/api/goals", headers=h1, json={"name": "G1", "category": "c"})
    goal_id = g1.json()["id"]

    await client.post(
        f"/api/goals/{goal_id}/progress",
        headers=h1,
        json={"note": "Progress", "sentiment": 3, "date": "2026-05-02"},
    )

    res = await client.get(f"/api/goals/{goal_id}/progress", headers=h2)
    assert res.status_code == 404
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd backend && python -m pytest tests/domains/test_goal_progress.py -v
```

Expected: FAIL — routes don't exist yet.

- [ ] **Step 3: Add Pydantic schemas**

In `backend/app/domains/goals/schemas.py`, add:

```python
class GoalProgressCreate(BaseModel):
    note: str
    sentiment: int = 3
    date: date


class GoalProgressResponse(BaseModel):
    id: str
    goal_id: str
    note: str
    sentiment: int
    status: str
    date: date
    created_at: datetime

    model_config = {"from_attributes": True}
```

- [ ] **Step 4: Create progress_service.py**

Create `backend/app/domains/goals/progress_service.py`:

```python
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.goals.models import GoalProgress


async def list_progress(
    db: AsyncSession, user_id: str, goal_id: str
) -> list[GoalProgress]:
    result = await db.execute(
        select(GoalProgress)
        .where(GoalProgress.user_id == user_id, GoalProgress.goal_id == goal_id)
        .order_by(GoalProgress.date.desc())
    )
    return list(result.scalars().all())


async def list_progress_since(
    db: AsyncSession, user_id: str, since: date
) -> list[GoalProgress]:
    result = await db.execute(
        select(GoalProgress)
        .where(GoalProgress.user_id == user_id, GoalProgress.date >= since)
        .order_by(GoalProgress.date.desc())
    )
    return list(result.scalars().all())


async def create_progress(
    db: AsyncSession, user_id: str, goal_id: str, data: dict
) -> GoalProgress:
    progress = GoalProgress(user_id=user_id, goal_id=goal_id, **data)
    db.add(progress)
    await db.flush()
    return progress
```

- [ ] **Step 5: Add routes to goals router**

In `backend/app/domains/goals/router.py`, add the import and two new routes after the existing `delete_goal_route`:

Add to imports:
```python
from app.domains.goals.schemas import GoalCreate, GoalProgressCreate, GoalProgressResponse, GoalResponse, GoalUpdate
from app.domains.goals.service import create_goal, delete_goal, get_goal, list_goals, update_goal
from app.domains.goals.progress_service import create_progress, list_progress
```

Add routes:
```python
@router.get("/{goal_id}/progress", response_model=list[GoalProgressResponse])
async def list_progress_route(
    goal_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = await get_goal(db, current_user.id, goal_id)
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    entries = await list_progress(db, current_user.id, goal_id)
    return [GoalProgressResponse.model_validate(e) for e in entries]


@router.post("/{goal_id}/progress", response_model=GoalProgressResponse)
async def create_progress_route(
    goal_id: str,
    req: GoalProgressCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = await get_goal(db, current_user.id, goal_id)
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    entry = await create_progress(db, current_user.id, goal_id, req.model_dump())
    return GoalProgressResponse.model_validate(entry)
```

- [ ] **Step 6: Run tests to verify they pass**

```bash
cd backend && python -m pytest tests/domains/test_goal_progress.py -v
```

Expected: All 4 tests PASS.

- [ ] **Step 7: Commit**

```bash
git add backend/app/domains/goals/progress_service.py backend/app/domains/goals/schemas.py backend/app/domains/goals/router.py backend/tests/domains/test_goal_progress.py
git commit -m "feat: goal progress service, router, and tests"
```

---

### Task 3: Extraction Prompt Fix — Route Progress to `goal_progress`, Stop Mis-Classifying Reflections as Tasks

**Files:**
- Modify: `backend/app/ai/prompts.py`
- Modify: `backend/app/ai/schemas.py`
- Modify: `backend/tests/test_extraction.py`

- [ ] **Step 1: Write failing tests for extraction behavior**

Add to `backend/tests/test_extraction.py`:

```python
async def test_triage_reflection_does_not_flag_tasks():
    """A reflective statement about past progress should not trigger has_tasks."""
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)

    triage_json = json.dumps(
        {
            "has_tasks": False,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": True,
            "has_mental": False,
            "has_events": False,
            "has_goal_progress": True,
        }
    )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(triage_json)):
        result = await engine.triage(
            "Made lovely progress on Jarvis today but sleeping very late. Sleeping now at 2."
        )
        assert result.has_tasks is False
        assert result.has_sleep is True
        assert result.has_goal_progress is True


async def test_extract_goal_progress_item():
    """Goal progress reflections should produce goal_progress items, not tasks."""
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)

    extract_json = json.dumps(
        {
            "items": [
                {
                    "type": "goal_progress",
                    "body_text": "Made lovely progress on Jarvis today",
                    "parsed_data": {"sentiment": 5, "note": "Made lovely progress on Jarvis today"},
                    "goal_id": "g1",
                },
                {
                    "type": "sleep",
                    "body_text": "Sleeping now at 2",
                    "parsed_data": {"bed_time": "02:00"},
                    "goal_id": None,
                },
            ]
        }
    )

    triage = TriageResult(has_sleep=True, has_goal_progress=True)
    goals = [{"id": "g1", "name": "Build Jarvis", "description": "Ship the AI life coach app"}]

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(extract_json)):
        result = await engine.extract_from_triage(
            "Made lovely progress on Jarvis today but sleeping very late. Sleeping now at 2.",
            triage,
            goals,
        )
        assert len(result.items) == 2
        types = [item.type for item in result.items]
        assert "goal_progress" in types
        assert "task" not in types
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd backend && python -m pytest tests/test_extraction.py::test_triage_reflection_does_not_flag_tasks tests/test_extraction.py::test_extract_goal_progress_item -v
```

Expected: FAIL — `TriageResult` has no `has_goal_progress` field yet.

- [ ] **Step 3: Add `has_goal_progress` to TriageResult**

In `backend/app/ai/schemas.py`, modify `TriageResult`:

```python
class TriageResult(BaseModel):
    has_tasks: bool = False
    has_fitness: bool = False
    has_nutrition: bool = False
    has_sleep: bool = False
    has_mental: bool = False
    has_events: bool = False
    has_goal_progress: bool = False
```

- [ ] **Step 4: Formalize `goal_updates` in ExtractionResult**

In `backend/app/ai/schemas.py`, replace the `goal_updates` TODO line in `ExtractionResult`:

```python
class ExtractedGoalProgress(BaseModel):
    goal_id: str
    note: str
    sentiment: int = 3

class ExtractionResult(BaseModel):
    tasks: list[ExtractedTask] = []
    physical_fitness: list[ExtractedFitness] = []
    nutrition: list[ExtractedNutrition] = []
    sleep: list[ExtractedSleep] = []
    mental_fitness: list[ExtractedMental] = []
    generic_events: list[ExtractedEvent] = []
    goal_progress: list[ExtractedGoalProgress] = []
```

- [ ] **Step 5: Update the triage prompt**

In `backend/app/ai/prompts.py`, update `triage_prompt`:

```python
def triage_prompt(journal_text: str) -> tuple[str, str]:
    system = (
        f"{WITNESS_FRAMING}\n\n"
        "Determine which life domains are mentioned in this journal entry. "
        "Return JSON with boolean fields: has_tasks, has_fitness, has_nutrition, "
        "has_sleep, has_mental, has_events, has_goal_progress. "
        "Only set true if the entry explicitly mentions or clearly implies activity in that domain.\n\n"
        "Classification guidance:\n"
        "- has_tasks: only for FUTURE actionable commitments the user intends to do "
        '(e.g. "I need to call amma", "finish the report by Friday"). '
        "Past-tense reflections about work done are NOT tasks.\n"
        "- has_goal_progress: when the user reflects on progress, effort, or feelings "
        "about an ongoing goal — positive OR negative "
        '(e.g. "made great progress on X", "struggling with Y lately").'
    )
    user = f"Journal entry:\n---\n{journal_text}\n---"
    return system, user
```

- [ ] **Step 6: Update the extraction prompt**

In `backend/app/ai/prompts.py`, update the `extraction_prompt` function. Add `"goal_progress"` to the type list and add the `goal_progress` parsed_data schema:

Replace the type list line:
```python
'- type: one of "task", "workout", "meal", "sleep", "mood", "mental", "event", "goal_progress"\n'
```

Add after the event parsed_data line:
```python
"  - goal_progress: {sentiment (1-5, where 1=frustrated 3=neutral 5=elated), "
"note (what the user said about their progress)}\n"
```

Add classification guidance before the `"Return JSON"` line:
```python
"Classification guidance:\n"
"- task: ONLY future-oriented actionable items the user intends to do. "
"Past-tense statements about work completed are NOT tasks.\n"
"- goal_progress: reflections on progress, effort, or feelings about a goal. "
"If the user mentions working on or making progress on something that matches a goal, "
"use goal_progress with the matching goal_id.\n\n"
```

- [ ] **Step 7: Update the reparse prompt**

In `backend/app/ai/prompts.py`, update `reparse_prompt` to include `"goal_progress"` in the type list:

```python
'- type: one of "task", "workout", "meal", "sleep", "mood", "mental", "event", "goal_progress"\n'
```

- [ ] **Step 8: Run all extraction tests**

```bash
cd backend && python -m pytest tests/test_extraction.py -v
```

Expected: All tests PASS (existing + 2 new).

- [ ] **Step 9: Commit**

```bash
git add backend/app/ai/prompts.py backend/app/ai/schemas.py backend/tests/test_extraction.py
git commit -m "feat: add goal_progress to extraction pipeline — stop classifying reflections as tasks"
```

---

### Task 4: Materialize Goal Progress Suggestions

**Files:**
- Modify: `backend/app/domains/suggestions/service.py`
- Modify: `backend/tests/domains/test_suggestions.py`

- [ ] **Step 1: Write failing test for goal_progress approval**

Add to `backend/tests/domains/test_suggestions.py`:

```python
async def test_approve_goal_progress_creates_progress_record(client, db):
    res = await client.post(
        "/api/auth/register",
        json={"email": "gp@example.com", "password": "secret123", "name": "Test"},
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    user_id = res.json()["user"]["id"]

    goal_res = await client.post(
        "/api/goals", headers=headers, json={"name": "Build Jarvis", "category": "projects"}
    )
    goal_id = goal_res.json()["id"]

    suggestion = Suggestion(
        user_id=user_id,
        type="goal_progress",
        body_text="Made lovely progress on Jarvis today",
        parsed_data={"sentiment": 5, "note": "Made lovely progress on Jarvis today"},
        goal_id=goal_id,
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    res = await client.post(f"/api/suggestions/{suggestion.id}/approve", headers=headers)
    assert res.status_code == 200
    assert res.json()["created_record"]["table"] == "goal_progress"

    progress = await client.get(f"/api/goals/{goal_id}/progress", headers=headers)
    assert len(progress.json()) == 1
    assert progress.json()[0]["sentiment"] == 5
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd backend && python -m pytest tests/domains/test_suggestions.py::test_approve_goal_progress_creates_progress_record -v
```

Expected: FAIL — `goal_progress` not in `MATERIALIZE_MAP`.

- [ ] **Step 3: Add materializer**

In `backend/app/domains/suggestions/service.py`, add the import and materializer function:

Add to imports:
```python
from app.domains.goals.models import GoalProgress
```

Add the materializer function (after `_materialize_event`):
```python
def _materialize_goal_progress(
    db: AsyncSession, user_id: str, suggestion: Suggestion
) -> GoalProgress:
    parsed = suggestion.parsed_data
    record = GoalProgress(
        user_id=user_id,
        goal_id=suggestion.goal_id,
        source_id=suggestion.input_source_id,
        note=parsed.get("note", suggestion.body_text),
        sentiment=parsed.get("sentiment", 3),
        date=date.today(),
        status="confirmed",
    )
    db.add(record)
    return record
```

Add to `MATERIALIZE_MAP`:
```python
MATERIALIZE_MAP = {
    "task": ("tasks", _materialize_task),
    "workout": ("fitness", _materialize_fitness),
    "meal": ("nutrition", _materialize_nutrition),
    "sleep": ("sleep", _materialize_sleep),
    "mood": ("mental", _materialize_mental),
    "mental": ("mental", _materialize_mental),
    "event": ("events", _materialize_event),
    "goal_progress": ("goal_progress", _materialize_goal_progress),
}
```

- [ ] **Step 4: Run all suggestion tests**

```bash
cd backend && python -m pytest tests/domains/test_suggestions.py -v
```

Expected: All tests PASS (existing + 1 new).

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/suggestions/service.py backend/tests/domains/test_suggestions.py
git commit -m "feat: materialize goal_progress suggestions into GoalProgress records"
```

---

### Task 5: Wire Goal Progress into Narration's `_build_tending`

**Files:**
- Modify: `backend/app/ai/narration.py`
- Modify: `backend/tests/test_narration.py`

- [ ] **Step 1: Read existing narration tests to understand pattern**

```bash
cd backend && python -m pytest tests/test_narration.py -v
```

Understand current test pattern before adding to it.

- [ ] **Step 2: Write failing test for tending with goal progress**

Add to `backend/tests/test_narration.py` (following the existing test pattern — check what fixtures are available):

```python
async def test_tending_includes_goal_progress(db, client):
    from app.domains.goals.models import Goal, GoalProgress

    res = await client.post(
        "/api/auth/register",
        json={"email": "tend@example.com", "password": "secret123", "name": "Test"},
    )
    user_id = res.json()["user"]["id"]

    goal = Goal(user_id=user_id, name="Build Jarvis", category="projects")
    db.add(goal)
    await db.flush()

    progress = GoalProgress(
        user_id=user_id,
        goal_id=goal.id,
        note="Made lovely progress today",
        sentiment=5,
        date=date.today(),
    )
    db.add(progress)
    await db.flush()

    from app.ai.narration import _build_tending

    tending = await _build_tending(db, user_id)
    assert len(tending) == 1
    assert tending[0]["goal_name"] == "Build Jarvis"
    assert "progress" in tending[0]["effort_summary"].lower() or "update" in tending[0]["effort_summary"].lower()
```

- [ ] **Step 3: Run test to verify it fails**

```bash
cd backend && python -m pytest tests/test_narration.py::test_tending_includes_goal_progress -v
```

Expected: FAIL — `_build_tending` only counts tasks, not goal progress.

- [ ] **Step 4: Update `_build_tending` to include goal progress**

In `backend/app/ai/narration.py`, add the import:

```python
from app.domains.goals.models import Goal, GoalProgress
```

(Replace the existing `from app.domains.goals.models import Goal` line.)

Update `_build_tending` to also count goal progress entries:

```python
async def _build_tending(db: AsyncSession, user_id: str) -> list[dict]:
    week_ago = datetime.now() - timedelta(days=7)
    goals_result = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.status == "active")
    )
    goals = list(goals_result.scalars().all())

    tending = []
    for goal in goals:
        task_count_result = await db.execute(
            select(func.count())
            .select_from(Task)
            .where(
                Task.user_id == user_id,
                Task.goal_id == goal.id,
                Task.status == "confirmed",
                Task.created_at >= week_ago,
            )
        )
        task_count = task_count_result.scalar() or 0

        progress_count_result = await db.execute(
            select(func.count())
            .select_from(GoalProgress)
            .where(
                GoalProgress.user_id == user_id,
                GoalProgress.goal_id == goal.id,
                GoalProgress.date >= week_ago.date(),
            )
        )
        progress_count = progress_count_result.scalar() or 0

        parts = []
        if task_count > 0:
            parts.append(f"{task_count} task{'s' if task_count != 1 else ''} completed")
        if progress_count > 0:
            parts.append(f"{progress_count} progress update{'s' if progress_count != 1 else ''}")

        if parts:
            tending.append(
                {
                    "goal_id": goal.id,
                    "goal_name": goal.name,
                    "effort_summary": ", ".join(parts) + " this week",
                }
            )
    return tending
```

- [ ] **Step 5: Run all narration tests**

```bash
cd backend && python -m pytest tests/test_narration.py -v
```

Expected: All tests PASS (existing + 1 new).

- [ ] **Step 6: Commit**

```bash
git add backend/app/ai/narration.py backend/tests/test_narration.py
git commit -m "feat: include goal progress in narration tending data"
```

---

### Task 6: Wire Goal Progress into Weekly Summaries

**Files:**
- Modify: `backend/app/domains/weekly_summaries/service.py`
- Modify: `backend/app/ai/prompts.py`
- Modify: `backend/tests/domains/test_weekly_summaries.py`

- [ ] **Step 1: Read existing weekly summary tests**

```bash
cat backend/tests/domains/test_weekly_summaries.py
```

Understand the test pattern before adding.

- [ ] **Step 2: Update weekly summary service to query goal progress**

In `backend/app/domains/weekly_summaries/service.py`, add the import:

```python
from app.domains.goals.models import Goal, GoalProgress
```

(Replace the existing `from app.domains.goals.models import Goal` line.)

In the `generate` function, after the goals query (around line 62), add:

```python
    progress_result = await db.execute(
        select(GoalProgress)
        .where(
            GoalProgress.user_id == user_id,
            GoalProgress.date >= week_start,
            GoalProgress.date <= week_end,
        )
        .order_by(GoalProgress.date)
    )
    progress_entries = list(progress_result.scalars().all())
    goal_progress = [
        {"goal_id": p.goal_id, "note": p.note, "sentiment": p.sentiment, "date": str(p.date)}
        for p in progress_entries
    ]
```

Then pass `goal_progress` into the domain_summaries dict on the `weekly_summary_prompt` call:

```python
    system, user_msg = weekly_summary_prompt(
        user_name, push_level, journal_entries, {"goal_progress": goal_progress}, goals
    )
```

- [ ] **Step 3: Run existing weekly summary tests to ensure no regressions**

```bash
cd backend && python -m pytest tests/domains/test_weekly_summaries.py -v
```

Expected: All existing tests PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/app/domains/weekly_summaries/service.py
git commit -m "feat: include goal progress data in weekly summary generation"
```

---

### Task 7: Full Integration Test — End-to-End Extraction of Reflective Journal Entry

**Files:**
- Modify: `backend/tests/domains/test_journal.py`

- [ ] **Step 1: Read existing journal tests**

```bash
cat backend/tests/domains/test_journal.py
```

Understand the extraction test pattern.

- [ ] **Step 2: Write integration test**

Add to `backend/tests/domains/test_journal.py`:

```python
async def test_extraction_routes_reflection_to_goal_progress(client, db):
    """A reflective journal entry about goal progress should NOT create a task suggestion."""
    res = await client.post(
        "/api/auth/register",
        json={"email": "reflect@example.com", "password": "secret123", "name": "Test"},
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}

    # Create a goal
    goal_res = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Build Jarvis", "category": "projects"},
    )
    goal_id = goal_res.json()["id"]

    # Save journal entry
    await client.put(
        "/api/journal/2026-05-02",
        headers=headers,
        json={"text": "Made lovely progress on Jarvis today but sleeping very late. Sleeping now at 2"},
    )

    # Mock LLM to return goal_progress + sleep (NOT task)
    triage_json = json.dumps(
        {
            "has_tasks": False,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": True,
            "has_mental": False,
            "has_events": False,
            "has_goal_progress": True,
        }
    )
    extract_json = json.dumps(
        {
            "items": [
                {
                    "type": "goal_progress",
                    "body_text": "Made lovely progress on Jarvis today",
                    "parsed_data": {"sentiment": 5, "note": "Made lovely progress on Jarvis today"},
                    "goal_id": goal_id,
                },
                {
                    "type": "sleep",
                    "body_text": "Sleeping now at 2",
                    "parsed_data": {"bed_time": "02:00"},
                    "goal_id": None,
                },
            ]
        }
    )

    call_count = 0

    async def mock_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_json)

    with patch("app.ai.llm.acompletion", side_effect=mock_acompletion):
        res = await client.post("/api/journal/2026-05-02/extract", headers=headers)

    assert res.status_code == 200
    assert res.json()["items_extracted"] == 2

    # Verify suggestions: should have goal_progress and sleep, NOT task
    suggestions = await client.get("/api/suggestions", headers=headers)
    types = [s["type"] for s in suggestions.json()]
    assert "goal_progress" in types
    assert "sleep" in types
    assert "task" not in types
```

Add these imports at the top of the test file if not already present:
```python
import json
from unittest.mock import AsyncMock, patch
```

And add the helper if not present:
```python
def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock
```

- [ ] **Step 3: Run integration test**

```bash
cd backend && python -m pytest tests/domains/test_journal.py::test_extraction_routes_reflection_to_goal_progress -v
```

Expected: PASS.

- [ ] **Step 4: Run full test suite**

```bash
cd backend && python -m pytest -v
```

Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/tests/domains/test_journal.py
git commit -m "test: end-to-end integration test for goal progress extraction"
```
