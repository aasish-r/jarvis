# Journal Reflection Home Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Journal the permanent, date-addressable home for daily, weekly, and monthly reflection snapshots, with a quiet month calendar and no Progress archive.

**Architecture:** Reuse persisted daily and weekly records plus the existing minute scheduler. Add one user-scoped monthly record and service; Journal derives its calendar markers from compact weekly/monthly histories and reads only the selected date's details. Progress removes its archive consumer.

**Tech Stack:** FastAPI, async SQLAlchemy, Alembic, APScheduler, LiteLLMClient, React, TypeScript, TanStack Query, Vitest, Testing Library, Tailwind.

## Global Constraints

- Every data read and write filters by `user_id`.
- All LLM calls use `LiteLLMClient` and are audit logged.
- Reflection language is grounded, non-diagnostic, and uses witness framing.
- Stored snapshots are idempotent and are never rewritten by late data.
- Calendar marks weekly and monthly records only; it never marks daily entries.
- No new dependency, generic AI-content table, trend chart, score, or monthly notification.
- Before every commit run `cd backend && uv run ruff check . && uv run ruff format .` and `cd frontend && npm run lint`.

## File map

| File | Responsibility |
| --- | --- |
| `backend/app/domains/monthly_reflections/{models,schemas,service,router}.py` | Persist, generate, and expose monthly snapshots. |
| `backend/app/ai/{schemas,prompts}.py` | Structured monthly LLM result and prompt. |
| `backend/app/core/{scheduler.py,main.py}` | First-of-month generation and router wiring. |
| `backend/alembic/versions/*_add_monthly_reflections.py` | Monthly table and uniqueness constraint. |
| `frontend/src/components/JournalCalendar.tsx` | Accessible calendar and weekly/monthly markers. |
| `frontend/src/components/MonthlyReflection.tsx` | Read-only monthly narrative and question. |
| `frontend/src/{api/journal.ts,types/api.ts,pages/Journal.tsx}` | Detail/history reads and ordered Journal rendering. |
| `frontend/src/pages/Progress.tsx` | Remove archive rendering and requests. |

### Task 1: Persist and read monthly snapshots

**Files:** Create monthly model, schemas, service, router, migration, and `backend/tests/domains/test_monthly_reflections.py`; modify `backend/app/main.py` and `backend/tests/conftest.py`.

**Consumes:** The `DailyReflection` model pattern, `get_or_create(db, user_id)`, and current user auth dependency.

**Produces:** `MonthlyReflection` with unique `(user_id, month_start)`; `get_by_month(db, user_id, month_start)`; `list_history(db, user_id)`; `GET /api/monthly-reflections?month=YYYY-MM-DD`; `GET /api/monthly-reflections/history`.

- [ ] **Step 1: Write failing persistence and route tests**

```python
async def test_monthly_reflection_is_unique_per_user_and_month(db, sample_user):
    db.add_all([make_reflection(sample_user.id, date(2026, 7, 1)), make_reflection(sample_user.id, date(2026, 7, 1))])
    with pytest.raises(IntegrityError):
        await db.flush()

async def test_monthly_history_is_scoped_and_newest_first(client, auth_headers, db):
    response = await client.get("/api/monthly-reflections/history", headers=auth_headers)
    assert [row["month_start"] for row in response.json()] == ["2026-07-01", "2026-06-01"]
```

- [ ] **Step 2: Verify the tests fail**

Run: `cd backend && uv run pytest tests/domains/test_monthly_reflections.py -q`  
Expected: FAIL because the domain and routes do not exist.

- [ ] **Step 3: Implement the minimum record and reads**

Create the table with the same `id`, `user_id`, `narrative`, `reflection_question`, `push_level_used`, and `generated_at` shape as `DailyReflection`, replacing `date` with `month_start`. The Alembic upgrade creates `uq_user_monthly_reflection`; downgrade drops the table. Detail returns 404 when absent; history returns all records newest first. Wire model metadata and router in the existing locations.

- [ ] **Step 4: Verify the focused tests pass**

Run: `cd backend && uv run pytest tests/domains/test_monthly_reflections.py -q`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/monthly_reflections backend/app/main.py backend/tests/conftest.py backend/tests/domains/test_monthly_reflections.py backend/alembic/versions
git commit -m "feat: persist monthly reflections"
```

### Task 2: Generate the completed prior month at first-of-month 10 PM

**Files:** Modify `backend/app/ai/schemas.py`, `backend/app/ai/prompts.py`, `backend/app/domains/monthly_reflections/service.py`, `backend/app/core/scheduler.py`; extend monthly and scheduler tests.

**Consumes:** Task 1, the existing scheduler's `list_user_timezones()`, `LiteLLMClient`, audit logging, and wellbeing service boundary.

**Produces:** `MonthlyReflectionResult`, `monthly_reflection_prompt(...)`, `generate_if_missing(db, user_id, month_start, user_name)`, and `generate_monthly_for_user(user_id, month_start, user_name)`.

- [ ] **Step 1: Write failing idempotency and scheduler tests**

```python
@pytest.mark.asyncio
async def test_first_of_month_job_generates_previous_month(monkeypatch):
    monthly = AsyncMock()
    monkeypatch.setattr(scheduler_module, "generate_monthly_for_user", monthly)
    await _scheduled_reflections_job(now=datetime(2026, 8, 1, 16, 30, tzinfo=UTC))
    monthly.assert_awaited_once_with("ist", date(2026, 7, 1), "Isha")
```

Add a test that a stored `2026-07-01` monthly reflection returns without awaiting the LLM.

- [ ] **Step 2: Verify the tests fail**

Run: `cd backend && uv run pytest tests/domains/test_monthly_reflections.py tests/domains/test_gcal_scheduler.py -q`  
Expected: FAIL because monthly generation is absent.

- [ ] **Step 3: Implement the generator and scheduler branch**

The service loads journal entries, active goals, goal progress, and wellbeing summaries for `month_start` through its final calendar day. Its prompt returns only narrative and question, then logs `monthly_reflection` before persisting. In the existing per-user scheduler loop:

```python
if local_now.day == 1:
    previous_month_start = (local_now.date().replace(day=1) - timedelta(days=1)).replace(day=1)
    await generate_monthly_for_user(user_id, previous_month_start, user_name)
```

Keep the existing per-user exception boundary and independent commits. There is no monthly notification.

- [ ] **Step 4: Verify the tests pass**

Run: `cd backend && uv run pytest tests/domains/test_monthly_reflections.py tests/domains/test_gcal_scheduler.py -q`  
Expected: PASS for UTC and Asia/Kolkata first-of-month cases.

- [ ] **Step 5: Commit**

```bash
git add backend/app/ai/schemas.py backend/app/ai/prompts.py backend/app/domains/monthly_reflections/service.py backend/app/core/scheduler.py backend/tests/domains/test_monthly_reflections.py backend/tests/domains/test_gcal_scheduler.py
git commit -m "feat: schedule monthly reflections"
```

### Task 3: Add the Journal calendar

**Files:** Create `frontend/src/components/JournalCalendar.tsx` and its test; modify `frontend/src/types/api.ts`, `frontend/src/api/journal.ts`, and `frontend/src/api/weekly-summary.ts`.

**Consumes:** Existing `WeeklySummaryPreview`, Task 1's `MonthlyReflectionPreview`, and `formatLocalDate`.

**Produces:** `JournalCalendar({ selectedDate, weeklyDates, monthlyDates, onSelect })`, typed monthly API functions, and history responses.

- [ ] **Step 1: Write the failing marker and navigation test**

```tsx
render(<JournalCalendar selectedDate="2026-08-02" weeklyDates={new Set(["2026-08-02"])} monthlyDates={new Set(["2026-08-01"])} onSelect={vi.fn()} />);
expect(screen.getByTestId("journal-calendar-date-2026-08-02")).toHaveAttribute("data-reflection", "weekly");
expect(screen.getByTestId("journal-calendar-date-2026-08-01")).toHaveAttribute("data-reflection", "monthly");
expect(screen.getByTestId("journal-calendar-date-2026-08-03")).not.toHaveAttribute("data-reflection");
```

Also assert previous/next month selection updates the visible grid and keyboard movement reaches a neighboring date.

- [ ] **Step 2: Verify the test fails**

Run: `cd frontend && npm test -- --run src/__tests__/components/JournalCalendar.test.tsx`  
Expected: FAIL because `JournalCalendar` does not exist.

- [ ] **Step 3: Implement one dependency-free accessible month grid**

Render every day in the visible month, previous/next controls, and buttons with `aria-current="date"` for the selection. Apply `data-reflection="weekly"` or `"monthly"` only when the matching set contains the date. Use warm existing tokens and an aria-label that names a present weekly/monthly reflection. The selected date initially determines visible month. Do not fetch or show daily markers.

- [ ] **Step 4: Verify focused checks pass**

Run: `cd frontend && npm test -- --run src/__tests__/components/JournalCalendar.test.tsx && npm run typecheck`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/JournalCalendar.tsx frontend/src/__tests__/components/JournalCalendar.test.tsx frontend/src/types/api.ts frontend/src/api/journal.ts frontend/src/api/weekly-summary.ts
git commit -m "feat: add journal reflection calendar"
```

### Task 4: Make Journal render permanent reflection history

**Files:** Create `frontend/src/components/MonthlyReflection.tsx` and its test; modify `frontend/src/pages/Journal.tsx` and `frontend/src/__tests__/pages/Journal.test.tsx`.

**Consumes:** Task 3, current `DailyReflection` and `WeeklyReflection`, selected detail APIs, and monthly history/detail APIs.

**Produces:** Journal reflections ordered daily → weekly → monthly, with the editor first.

- [ ] **Step 1: Write the failing Sunday-first ordering test**

```tsx
renderAt("/journal?date=2026-11-01");
const editor = await screen.findByRole("textbox");
const daily = await screen.findByText("Your day");
const weekly = await screen.findByText("Your week");
const monthly = await screen.findByText("Your month");
expect(editor.compareDocumentPosition(daily) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
expect(daily.compareDocumentPosition(weekly) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
expect(weekly.compareDocumentPosition(monthly) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
```

Add tests for a normal stored daily reflection, a Sunday without a weekly record, and a first without a monthly record.

- [ ] **Step 2: Verify the tests fail**

Run: `cd frontend && npm test -- --run src/__tests__/pages/Journal.test.tsx src/__tests__/components/MonthlyReflection.test.tsx`  
Expected: FAIL because monthly data and calendar rendering are absent.

- [ ] **Step 3: Replace Journal's DateStrip and add conditional reads**

Keep `?date` behavior. Sunday reads its week from Monday start. A first reads the previous month's `month_start`. Calendar weekly dates are each history row's `week_start + 6 days`; monthly marker dates are each `month_start + 1 calendar month`. Continue mapping 404 detail reads to `null`. Leave Planner's shared `DateStrip` untouched.

- [ ] **Step 4: Verify Journal checks pass**

Run: `cd frontend && npm test -- --run src/__tests__/pages/Journal.test.tsx src/__tests__/components/JournalCalendar.test.tsx src/__tests__/components/DailyReflection.test.tsx src/__tests__/components/WeeklyReflection.test.tsx src/__tests__/components/MonthlyReflection.test.tsx && npm run typecheck`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/MonthlyReflection.tsx frontend/src/__tests__/components/MonthlyReflection.test.tsx frontend/src/pages/Journal.tsx frontend/src/__tests__/pages/Journal.test.tsx
git commit -m "feat: show monthly reflections in journal"
```

### Task 5: Remove Progress's duplicate archive

**Files:** Delete `frontend/src/components/WeeklyReflectionArchive.tsx` and its test; modify `frontend/src/pages/Progress.tsx` and its page test.

**Consumes:** Task 4's Journal ownership.

**Produces:** Progress without Weekly reflections rendering or requests.

- [ ] **Step 1: Change the Progress test first**

```tsx
expect(screen.queryByText("Weekly reflections")).not.toBeInTheDocument();
```

- [ ] **Step 2: Verify it fails**

Run: `cd frontend && npm test -- --run src/__tests__/pages/Progress.test.tsx`  
Expected: FAIL because the archive still renders.

- [ ] **Step 3: Remove the component import and every render branch**

Delete the archive and test. Retain `frontend/src/api/weekly-summary.ts`: the Journal calendar uses weekly history.

- [ ] **Step 4: Verify it passes**

Run: `cd frontend && npm test -- --run src/__tests__/pages/Progress.test.tsx`  
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/pages/Progress.tsx frontend/src/__tests__/pages/Progress.test.tsx frontend/src/components/WeeklyReflectionArchive.tsx frontend/src/__tests__/components/WeeklyReflectionArchive.test.tsx
git commit -m "refactor: keep reflections in journal"
```

### Task 6: Verify and release

**Files:** Modify only if a focused failure requires correction.

- [ ] **Step 1: Run backend verification**

Run: `cd backend && uv run pytest tests/domains/test_monthly_reflections.py tests/domains/test_gcal_scheduler.py tests/domains/test_daily_reflections.py tests/domains/test_weekly_summaries.py -q && uv run ruff check . && uv run ruff format .`  
Expected: PASS and no formatter changes.

- [ ] **Step 2: Run frontend verification**

Run: `cd frontend && npm test -- --run src/__tests__/pages/Journal.test.tsx src/__tests__/pages/Progress.test.tsx src/__tests__/components/JournalCalendar.test.tsx src/__tests__/components/MonthlyReflection.test.tsx && npm run lint && npm run typecheck && npm run build`  
Expected: PASS.

- [ ] **Step 3: Browser-verify the user flow**

From `/login`, verify Journal desktop/mobile for a populated Sunday, a populated first, a Sunday-first, and an empty date. Confirm calendar navigation, selected-date URL updates, only weekly/monthly markers, reflection order, no console errors, and no failed application requests. Open Progress and confirm no Weekly reflections archive appears.

- [ ] **Step 4: Push and monitor the exact commit**

```bash
git push origin main
git rev-parse HEAD
gh run list --commit "$(git rev-parse HEAD)" --limit 5
gh run watch <new-run-id> --exit-status
```

Report focused tests, lint/type/build, browser checks, the exact CI run, and deploy status separately.

## Plan self-review

- **Spec coverage:** Tasks 1–2 cover persisted, user-scoped monthly snapshots at first-of-month local 10 PM. Tasks 3–4 cover calendar navigation, marker rules, and reflection order. Task 5 removes Progress duplication. Task 6 verifies and releases.
- **No placeholders:** API names, test assertions, scheduling calculation, migration requirements, and commands are explicit. Alembic generates the revision identifier at creation time.
- **Type consistency:** `month_start` is a date in backend records and a `YYYY-MM-DD` frontend value. `generate_monthly_for_user(user_id, month_start, user_name)` is used consistently.
