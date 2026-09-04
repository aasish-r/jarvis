# Scheduled Journal Reflections Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace live Today narration with 10 PM local-time daily and Sunday weekly reflections shown below the Journal editor, with a weekly bell item and compact Progress archive.

**Architecture:** Persist a purpose-built daily reflection keyed by user/date and retain the existing weekly-summary record keyed by user/week. A minute scheduler finds users at their local 10 PM, generates idempotent snapshots, and creates a separate in-app notification for the weekly result. Journal consumes read-only reflection data; Progress consumes a compact weekly-history endpoint; the bell merges informational notifications with pending suggestions.

**Tech Stack:** FastAPI, SQLAlchemy async, Alembic, APScheduler, SQLite, React 19, TypeScript, React Query, React Router, Vitest, pytest.

## Global Constraints

- Use the user IANA timezone; 10 PM is the fixed local cutoff.
- Preserve all existing `weekly_summaries` rows and their `(user_id, week_start)` uniqueness.
- Store daily reflections in one purpose-built table; do not introduce a generic AI-content framework.
- No LLM call on Today or Journal page load.
- Journal editor and extraction controls render before any reflection content.
- Bell is one chronological feed; weekly items are informational and never use suggestion controls.
- Progress shows two recent weekly rows and one selected older reflection, never all history expanded.
- Every read/write is scoped by `user_id`; no new dependency or charting library.
- Before every commit run `cd backend && uv run ruff check . && uv run ruff format .` and `cd frontend && npm run lint`.

---

## Parallel execution map

| Wave | Agent ownership | Tasks | Dependency gate |
|---|---|---|---|
| 1 | A: persistence, B: shell cleanup, C: weekly history | 1, 2, 3 | Task 1 migration lands before any other migration is created |
| 2 | A: notification backend | 7 | Task 1 migration merged |
| 3 | A: daily/scheduler, B: Journal, C: Progress | 4, 5, 6 | Task 7 merged; Task 5 codes to Task 4’s declared daily-reflection API |
| 4 | A: bell UI | 8 | Tasks 5 and 7 merged |
| 5 | A: integration verification | 9 | Tasks 4–8 merged |

Do not let two agents create Alembic revisions. Task 1 owns the only migration. The frontend integrator in Task 5 owns additions to `frontend/src/types/api.ts`; other frontend tasks consume those exact exported interfaces.

### Task 1: Persist daily reflections and in-app notification read state

**Files:**

- Create: `backend/app/domains/daily_reflections/__init__.py`
- Create: `backend/app/domains/daily_reflections/models.py`
- Create: `backend/app/domains/daily_reflections/schemas.py`
- Create: one Alembic revision generated with message `add daily reflections and notification read state`
- Modify: `backend/app/domains/notifications/models.py`
- Modify: `backend/tests/conftest.py`
- Test: `backend/tests/domains/test_daily_reflections.py`

**Interfaces:**

- Produces `DailyReflection(user_id, date, narrative, reflection_question, push_level_used, generated_at)` with unique `(user_id, date)`.
- Produces `Notification.read_at: datetime | None` and database uniqueness for `(user_id, kind, ref_id)` when `ref_id` is non-null.
- Produces Pydantic `DailyReflectionResponse` with `id`, `date`, `narrative`, `reflection_question`, `push_level_used`, and `generated_at`.

- [ ] **Step 1: Write model-constraint tests**

```python
async def test_daily_reflection_is_unique_per_user_and_date(db, sample_user):
    db.add_all([make_reflection(sample_user.id, date(2026, 8, 2)), make_reflection(sample_user.id, date(2026, 8, 2))])
    with pytest.raises(IntegrityError):
        await db.flush()

async def test_notification_read_state_is_nullable(db, sample_user):
    notification = Notification(
        user_id=sample_user.id,
        kind="weekly_reflection_ready",
        payload={"title": "Weekly reflection", "body": "Ready"},
        deep_link="/journal?date=2026-08-02",
        send_at=datetime.now(UTC),
        read_at=None,
    )
    db.add(notification)
    await db.flush()
    assert notification.read_at is None
```

- [ ] **Step 2: Run the focused model tests and confirm they fail**

Run: `cd backend && uv run pytest tests/domains/test_daily_reflections.py -v`

Expected: import/model failure because the daily domain and `read_at` do not exist.

- [ ] **Step 3: Add the minimal SQLAlchemy model and schema**

```python
class DailyReflection(Base):
    __tablename__ = "daily_reflections"
    __table_args__ = (UniqueConstraint("user_id", "date", name="uq_user_daily_reflection"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    narrative: Mapped[str] = mapped_column(Text, nullable=False)
    reflection_question: Mapped[str] = mapped_column(Text, nullable=False)
    push_level_used: Mapped[int] = mapped_column(Integer, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
```

Add `read_at = mapped_column(DateTime, nullable=True)` to `Notification`. Generate one Alembic revision from the current single head, and import `DailyReflection` in test metadata setup.

- [ ] **Step 4: Run migration and focused tests**

Run: `cd backend && uv run alembic upgrade head && uv run pytest tests/domains/test_daily_reflections.py -v`

Expected: PASS.

- [ ] **Step 5: Commit the persistence foundation**

```bash
git add backend/app/domains/daily_reflections backend/app/domains/notifications/models.py backend/alembic/versions backend/tests/conftest.py backend/tests/domains/test_daily_reflections.py
git commit -m "feat: persist daily reflections"
```

### Task 2: Remove live Today narration and weekly-summary destination

**Files:**

- Delete: `frontend/src/hooks/useNarration.ts`
- Delete: `frontend/src/api/narration.ts`
- Delete: `frontend/src/pages/WeeklySummary.tsx`
- Delete: `frontend/src/__tests__/pages/WeeklySummary.test.tsx`
- Modify: `frontend/src/pages/Today.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/components/TopNav.tsx`
- Modify: `frontend/src/components/AppShell.tsx`
- Modify: `frontend/src/components/CompanionRail.tsx`
- Modify: `frontend/src/lib/pages.ts`
- Modify: `frontend/src/widgets/registry.ts`
- Modify: `frontend/src/types/api.ts`
- Test: `frontend/src/__tests__/pages/Today.test.tsx`
- Test: `frontend/src/__tests__/TopNav.test.tsx`

**Interfaces:**

- Removes `/api/narration/today`, `NarrationResponse`, `TendingItem`, `/weekly-summary`, and PageId `weekly_summary` consumers.
- Produces a Today page containing only the date orientation and `GCalReauthBanner`.

- [ ] **Step 1: Write the route and Today render tests**

```tsx
it("renders Today without requesting narration", () => {
  render(<Today />);
  expect(screen.getByText(/Monday/i)).toBeInTheDocument();
  expect(getTodayNarration).not.toHaveBeenCalled();
});

it("does not expose Weekly summary in Reflect", () => {
  render(<TopNav userName="Test" onLogout={vi.fn()} bellSlot={<div />} />);
  expect(screen.queryByText("Weekly summary")).not.toBeInTheDocument();
});
```

- [ ] **Step 2: Run the focused tests and confirm they fail**

Run: `cd frontend && npm test -- --run src/__tests__/pages/Today.test.tsx src/__tests__/TopNav.test.tsx`

Expected: FAIL because Today still calls `useNarration` and navigation still contains the route.

- [ ] **Step 3: Delete the live-narration and standalone-summary surface**

Keep Today as the existing centered, warm page with date label and GCal banner. Remove all app-shell, rail, registry, nav, route, type, hook, API, page, and test references listed above. Do not add a legacy redirect.

- [ ] **Step 4: Run focused frontend checks**

Run: `cd frontend && npm test -- --run src/__tests__/pages/Today.test.tsx src/__tests__/TopNav.test.tsx && npm run typecheck`

Expected: PASS.

- [ ] **Step 5: Commit frontend cleanup**

```bash
git add frontend/src
git commit -m "feat: remove live today narration"
```

### Task 3: Expose compact weekly history

**Files:**

- Modify: `backend/app/domains/weekly_summaries/schemas.py`
- Modify: `backend/app/domains/weekly_summaries/service.py`
- Modify: `backend/app/domains/weekly_summaries/router.py`
- Test: `backend/tests/domains/test_weekly_summaries.py`

**Interfaces:**

- Produces `WeeklySummaryPreview(week_start, week_end, narrative_preview, generated_at)`.
- Produces `GET /api/weekly-summary/history` ordered newest first and scoped to the current user.
- Retains `GET /api/weekly-summary?week=2026-07-27` as the full-detail shape.

- [ ] **Step 1: Write history API tests**

```python
async def test_history_returns_newest_two_for_current_user(client, auth_headers, db, sample_user):
    await seed_weeks(db, sample_user.id, [date(2026, 7, 13), date(2026, 7, 20), date(2026, 7, 27)])
    response = await client.get("/api/weekly-summary/history", headers=auth_headers)
    assert [item["week_start"] for item in response.json()] == ["2026-07-27", "2026-07-20"]

async def test_history_does_not_return_another_users_summary(client, auth_headers, db, sample_user):
    other = User(email="other@example.com", password_hash="hash", name="Other")
    db.add(other)
    await db.flush()
    await seed_weeks(db, other.id, [date(2026, 7, 27)])
    response = await client.get("/api/weekly-summary/history", headers=auth_headers)
    assert response.json() == []
```

- [ ] **Step 2: Run the focused history tests and confirm they fail**

Run: `cd backend && uv run pytest tests/domains/test_weekly_summaries.py -k history -v`

Expected: FAIL with 404 because `/history` does not exist.

- [ ] **Step 3: Implement one compact read query**

```python
async def list_history(db: AsyncSession, user_id: str) -> list[WeeklySummary]:
    rows = await db.execute(
        select(WeeklySummary)
        .where(WeeklySummary.user_id == user_id)
        .order_by(WeeklySummary.week_start.desc())
        .limit(2)
    )
    return list(rows.scalars())
```

Return `week_end = week_start + timedelta(days=6)` and truncate `narrative` to 160 characters only in the response mapping. Keep full summaries behind the existing detail endpoint.

- [ ] **Step 4: Run the weekly-summary suite**

Run: `cd backend && uv run pytest tests/domains/test_weekly_summaries.py tests/test_weekly_summary_wellbeing.py -v`

Expected: PASS.

- [ ] **Step 5: Commit weekly history**

```bash
git add backend/app/domains/weekly_summaries backend/tests/domains/test_weekly_summaries.py
git commit -m "feat: add weekly reflection history"
```

### Task 4: Generate persisted reflections at local 10 PM

**Files:**

- Modify: `backend/app/ai/narration.py`
- Modify: `backend/app/ai/prompts.py`
- Modify: `backend/app/ai/schemas.py`
- Create: `backend/app/domains/daily_reflections/service.py`
- Create: `backend/app/domains/daily_reflections/router.py`
- Modify: `backend/app/domains/weekly_summaries/service.py`
- Modify: `backend/app/domains/journal/service.py`
- Modify: `backend/app/core/scheduler.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/domains/test_daily_reflections.py`
- Test: `backend/tests/domains/test_gcal_scheduler.py`
- Test: `backend/tests/test_narration.py`

**Interfaces:**

- Produces `daily_reflections.service.generate_if_missing(db, user_id, local_date, user_name) -> DailyReflection`.
- Produces `weekly_summaries.service.generate_if_missing(db, user_id, week_start) -> tuple[WeeklySummary, bool]` where `bool` is true only for a new persisted row.
- Produces `GET /api/daily-reflections?date=YYYY-MM-DD`, returning 404 when absent.
- Removes `generate_today` and `/api/narration/today`.

- [ ] **Step 1: Write failing service and scheduler tests**

```python
async def test_generate_daily_reflection_returns_existing_without_calling_llm(db, sample_user, monkeypatch):
    existing = await seed_daily_reflection(db, sample_user.id, date(2026, 8, 2))
    complete = AsyncMock()
    monkeypatch.setattr(LiteLLMClient, "complete", complete)
    result = await generate_if_missing(db, sample_user.id, date(2026, 8, 2), sample_user.name)
    assert result.id == existing.id
    complete.assert_not_awaited()

async def test_reflection_job_generates_daily_and_weekly_only_at_sunday_2200(monkeypatch):
    await _scheduled_reflections_job(now=datetime(2026, 8, 2, 16, 30, tzinfo=UTC))
    assert daily_called and weekly_called
```

- [ ] **Step 2: Run the focused tests and confirm they fail**

Run: `cd backend && uv run pytest tests/domains/test_daily_reflections.py tests/domains/test_gcal_scheduler.py -k 'reflection or daily' -v`

Expected: FAIL because the services and job do not exist.

- [ ] **Step 3: Reuse aggregation, add a narrow daily prompt, and make weekly generation idempotent**

Parameterize narration’s current aggregation as `aggregate_day(db, user_id, day)` so the daily service reads exactly the cutoff day. Define:

```python
class DailyReflectionResult(BaseModel):
    narrative: str
    reflection_question: str
```

Call `LiteLLMClient.complete` only after querying for an existing daily row. Keep audit logging under `daily_reflection`. For weekly generation, query `get_by_week` before the LLM in `generate_if_missing`; leave the manual router’s explicit regeneration behavior separate. Delete the Saturday journal-extraction trigger and its now-unused `timedelta` import.

- [ ] **Step 4: Add a single minute scheduler job**

```python
async def _scheduled_reflections_job(now: datetime | None = None) -> None:
    instant = now or datetime.now(UTC)
    for user_id, user_name, timezone_name in await list_user_timezones():
        local_now = instant.astimezone(ZoneInfo(timezone_name))
        if local_now.hour != 22 or local_now.minute != 0:
            continue
        await generate_daily_for_user(user_id, local_now.date())
        if local_now.weekday() == 6:
            await generate_weekly_for_user(user_id, local_now.date() - timedelta(days=6))
```

Use a fresh async session and per-user `try/except` for each iteration; commit a successful user independently. Register it with `CronTrigger.from_crontab("* * * * *")`, `max_instances=1`, and `coalesce=True`. Do not backfill after downtime in this version.

- [ ] **Step 5: Run backend validation**

Run: `cd backend && uv run pytest tests/domains/test_daily_reflections.py tests/domains/test_weekly_summaries.py tests/domains/test_gcal_scheduler.py tests/test_narration.py -v`

Expected: PASS, including no duplicate LLM call on rerun and one user failure not blocking another.

- [ ] **Step 6: Commit scheduled generation**

```bash
git add backend/app/ai backend/app/core/scheduler.py backend/app/domains/daily_reflections backend/app/domains/journal/service.py backend/app/domains/weekly_summaries backend/app/main.py backend/tests
git commit -m "feat: schedule journal reflections"
```

### Task 5: Render stored daily and weekly reflections in Journal

**Files:**

- Create: `frontend/src/components/DailyReflection.tsx`
- Create: `frontend/src/components/WeeklyReflection.tsx`
- Modify: `frontend/src/api/journal.ts`
- Modify: `frontend/src/pages/Journal.tsx`
- Modify: `frontend/src/types/api.ts`
- Test: `frontend/src/__tests__/components/DailyReflection.test.tsx`
- Test: `frontend/src/__tests__/components/WeeklyReflection.test.tsx`
- Test: `frontend/src/__tests__/pages/Journal.test.tsx`

**Interfaces:**

- Consumes `GET /api/daily-reflections?date=2026-08-02` and existing weekly detail endpoint.
- Produces `DailyReflection`, `WeeklySummary`, and `Journal` query key `['journal-reflections', selectedDate]`.
- Deep link format is `/journal?date=YYYY-MM-DD`.

- [ ] **Step 1: Write rendering and query-string tests**

```tsx
it("keeps the editor before Sunday reflections", async () => {
  renderAt("/journal?date=2026-08-02");
  expect(screen.getByRole("textbox")).toAppearBefore(screen.getByText("Your day"));
  expect(screen.getByText("Your day")).toAppearBefore(screen.getByText("Your week"));
});

it("shows no reflection chrome before a stored record exists", async () => {
  mockReflections({ daily: null, weekly: null });
  renderAt("/journal?date=2026-08-01");
  expect(screen.queryByText("Your day")).not.toBeInTheDocument();
});
```

- [ ] **Step 2: Run the focused Journal tests and confirm they fail**

Run: `cd frontend && npm test -- --run src/__tests__/pages/Journal.test.tsx src/__tests__/components/DailyReflection.test.tsx src/__tests__/components/WeeklyReflection.test.tsx`

Expected: FAIL because the components and reflection query do not exist.

- [ ] **Step 3: Add read-only reflection components and Journal data fetching**

Move the existing full weekly rendering—including `pattern.observation`, wins, wellbeing categories/distractions, and question—into `WeeklyReflection`. Add `DailyReflection` with narrative and question only. In Journal, read `date` from `useSearchParams`; DateStrip changes the same parameter, and an absent/invalid value falls back to `todayLocalIso()`.

Fetch daily reflection first. Only calculate Monday and request the weekly detail when the selected date is Sunday. Treat 404 as `null`; do not display loading, error, or empty cards for reflections. Render both after the existing extraction feedback.

- [ ] **Step 4: Run focused frontend validation**

Run: `cd frontend && npm test -- --run src/__tests__/pages/Journal.test.tsx src/__tests__/components/DailyReflection.test.tsx src/__tests__/components/WeeklyReflection.test.tsx && npm run typecheck`

Expected: PASS.

- [ ] **Step 5: Commit Journal reflections**

```bash
git add frontend/src/components/DailyReflection.tsx frontend/src/components/WeeklyReflection.tsx frontend/src/api/journal.ts frontend/src/pages/Journal.tsx frontend/src/types/api.ts frontend/src/__tests__
git commit -m "feat: show reflections in journal"
```

### Task 6: Add the compact Progress weekly archive

**Files:**

- Create: `frontend/src/components/WeeklyReflectionArchive.tsx`
- Modify: `frontend/src/api/weekly-summary.ts`
- Modify: `frontend/src/pages/Progress.tsx`
- Test: `frontend/src/__tests__/components/WeeklyReflectionArchive.test.tsx`
- Test: `frontend/src/__tests__/pages/Progress.test.tsx`

**Interfaces:**

- Consumes `GET /api/weekly-summary/history` and existing `getByWeek(weekStart)`.
- Consumes `WeeklyReflection` from Task 5.
- Produces `WeeklyReflectionArchive` that accepts no goal or calendar props.

- [ ] **Step 1: Write archive behavior tests**

```tsx
it("shows two recent weeks and one selected older full reflection", async () => {
  mockHistory([week3, week2, week1]);
  render(<WeeklyReflectionArchive />);
  expect(screen.getAllByRole("button", { name: /Jul/i })).toHaveLength(2);
  await user.selectOptions(screen.getByLabelText("Older weekly reflection"), week1.week_start);
  expect(await screen.findByText(week1.narrative)).toBeInTheDocument();
});

it("renders the archive when there are no active goals", async () => {
  mockGoals([]);
  render(<Progress />);
  expect(await screen.findByText("Weekly reflections")).toBeInTheDocument();
});
```

- [ ] **Step 2: Run the focused Progress tests and confirm they fail**

Run: `cd frontend && npm test -- --run src/__tests__/components/WeeklyReflectionArchive.test.tsx src/__tests__/pages/Progress.test.tsx`

Expected: FAIL because Progress returns before an archive can render.

- [ ] **Step 3: Implement independent archive state**

`WeeklyReflectionArchive` requests compact history, displays exactly its two returned preview rows, and requests full detail only after a row click or the `Older weekly reflection` select changes. Do not fetch all full summaries. Refactor Progress so its calendar area retains its existing loading/error/no-goal states while the archive renders after that area in every state.

- [ ] **Step 4: Run Progress validation**

Run: `cd frontend && npm test -- --run src/__tests__/components/WeeklyReflectionArchive.test.tsx src/__tests__/pages/Progress.test.tsx && npm run typecheck`

Expected: PASS.

- [ ] **Step 5: Commit the archive**

```bash
git add frontend/src/components/WeeklyReflectionArchive.tsx frontend/src/api/weekly-summary.ts frontend/src/pages/Progress.tsx frontend/src/__tests__
git commit -m "feat: add weekly reflection archive"
```

### Task 7: Add the in-app notification contract and weekly-ready creator

**Files:**

- Modify: `backend/app/domains/notifications/schemas.py`
- Modify: `backend/app/domains/notifications/service.py`
- Modify: `backend/app/domains/notifications/router.py`
- Modify: `backend/app/core/scheduler.py`
- Test: `backend/tests/domains/test_notifications_dispatch.py`
- Test: `backend/tests/domains/test_notifications_inbox.py`

**Interfaces:**

- Produces `GET /api/notifications/inbox` returning `InAppNotification[]` with `id`, `kind`, `title`, `body`, `deep_link`, `created_at`, `read_at`.
- Produces `POST /api/notifications/{id}/read` scoped to the current user.
- Produces `create_weekly_ready(db, user_id, week_start, summary_id)` idempotently with deep link `/journal?date=2026-08-02`.

- [ ] **Step 1: Write backend inbox/idempotence tests**

```python
async def test_weekly_ready_is_visible_when_external_delivery_failed(db, sample_user):
    item = await create_weekly_ready(db, sample_user.id, date(2026, 7, 27), "summary-id")
    item.status = "failed"
    await db.flush()
    assert item in await list_inbox(db, sample_user.id)

async def test_mark_read_cannot_read_another_users_notification(client, auth_headers, db, sample_user):
    other = User(email="other@example.com", password_hash="hash", name="Other")
    db.add(other)
    await db.flush()
    other_item = await create_weekly_ready(db, other.id, date(2026, 7, 27), "summary-id")
    response = await client.post(f"/api/notifications/{other_item.id}/read", headers=auth_headers)
    assert response.status_code == 404
```

- [ ] **Step 2: Run backend inbox tests and confirm they fail**

Run: `cd backend && uv run pytest tests/domains/test_notifications_inbox.py -v`

Expected: FAIL because the inbox/read endpoints and idempotent creator do not exist.

- [ ] **Step 3: Implement the in-app notification contract**

Keep external `Notification.status` semantics unchanged. `create_weekly_ready` must first query by user/kind/ref_id and return an existing item, never cancel-and-recreate it. In the scheduler, call it only when `generate_if_missing` reports a newly created weekly summary. Inbox lists weekly-ready notifications regardless of sent/failed external status; mark-read sets only `read_at`.

- [ ] **Step 4: Run backend notification validation**

Run: `cd backend && uv run pytest tests/domains/test_notifications_dispatch.py tests/domains/test_notifications_inbox.py -v`

Expected: PASS.

- [ ] **Step 5: Commit the notification contract**

```bash
git add backend/app/domains/notifications backend/tests/domains/test_notifications_dispatch.py backend/tests/domains/test_notifications_inbox.py
git commit -m "feat: add weekly reflection inbox"
```

### Task 8: Render the weekly-ready item in the bell

**Files:**

- Create: `frontend/src/hooks/useNotificationInbox.ts`
- Create: `frontend/src/components/WeeklyReflectionBellItem.tsx`
- Modify: `frontend/src/api/notifications.ts`
- Modify: `frontend/src/components/BellDropdown.tsx`
- Test: `frontend/src/__tests__/components/BellDropdown.test.tsx`

**Interfaces:**

- Consumes Task 7 `GET /api/notifications/inbox` and `POST /api/notifications/{id}/read`.
- Consumes Task 5 Journal deep links in the form `/journal?date=2026-08-02`.

- [ ] **Step 1: Write mixed-feed tests**

```tsx
it("mixes a weekly item with suggestions by newest timestamp", async () => {
  mockInbox([weeklyReadyAt("2026-08-02T16:30:00Z")]);
  mockSuggestions([suggestionAt("2026-08-02T16:00:00Z")]);
  render(<BellDropdown />);
  await user.click(screen.getByLabelText(/Notifications/));
  expect(screen.getAllByRole("article")[0]).toHaveTextContent("Your weekly reflection is ready");
  expect(screen.queryByRole("button", { name: /Approve/i })).not.toBeInTheDocument();
});
```

- [ ] **Step 2: Run the Bell test and confirm it fails**

Run: `cd frontend && npm test -- --run src/__tests__/components/BellDropdown.test.tsx`

Expected: FAIL because the dropdown only queries suggestions.

- [ ] **Step 3: Implement the single chronological frontend feed**

Add `listInbox` and `markRead` to the existing notifications API. Keep `BellCard` suggestion-only. Normalize to:

```ts
type BellFeedItem =
  | { kind: "suggestion"; created_at: string; suggestion: Suggestion }
  | { kind: "notification"; created_at: string; notification: InAppNotification };
```

Sort descending once in `BellDropdown`. A weekly item awaits `markRead`, closes the dropdown, and uses `useNavigate()` with `deep_link`. Badge count is pending suggestions plus unread inbox items.

- [ ] **Step 4: Run Bell validation and commit**

Run: `cd frontend && npm test -- --run src/__tests__/components/BellDropdown.test.tsx && npm run typecheck`

```bash
git add frontend/src/api/notifications.ts frontend/src/components/BellDropdown.tsx frontend/src/components/WeeklyReflectionBellItem.tsx frontend/src/hooks/useNotificationInbox.ts frontend/src/__tests__/components/BellDropdown.test.tsx
git commit -m "feat: show weekly reflection bell item"
```

### Task 9: Integrate, browser-verify, and publish scoped work

**Files:**

- Modify only files required to repair failing integration tests from Tasks 1–7.
- Test: affected backend and frontend suites from Tasks 1–7.

**Interfaces:**

- Verifies the completed API, scheduler, Journal, Progress, bell, route, and navigation contracts.

- [ ] **Step 1: Run the focused full feature checks**

Run:

```bash
cd backend && uv run pytest tests/domains/test_daily_reflections.py tests/domains/test_weekly_summaries.py tests/domains/test_notifications_inbox.py tests/domains/test_notifications_dispatch.py tests/domains/test_gcal_scheduler.py -v
cd frontend && npm test -- --run src/__tests__/pages/Today.test.tsx src/__tests__/pages/Journal.test.tsx src/__tests__/pages/Progress.test.tsx src/__tests__/components/BellDropdown.test.tsx src/__tests__/components/DailyReflection.test.tsx src/__tests__/components/WeeklyReflection.test.tsx src/__tests__/components/WeeklyReflectionArchive.test.tsx
cd frontend && npm run typecheck && npm run build
```

- [ ] **Step 2: Run required lint checks**

Run:

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd frontend && npm run lint
```

Expected: all commands pass with no formatting changes.

- [ ] **Step 3: Browser-check the complete flow**

Use the local browser workflow. Start at `/login`; then verify:

1. `/` has no narration request in the network panel and remains visually calm.
2. `/journal?date=2026-08-02` shows editor/controls, then daily reflection, then weekly reflection; `/journal?date=2026-08-01` has no weekly section.
3. Bell shows the weekly item mixed with suggestions, no approve/dismiss actions on the weekly item, and opens its Journal deep link.
4. `/progress` shows two compact weekly rows, opens one selected older reflection, and remains usable with an empty goal state.
5. Journal and Progress render correctly at desktop and mobile widths with no console errors.

- [ ] **Step 4: Commit no additional integration work unless a focused check fails**

If a focused check fails, return the defect to the task owner, add the exact repaired file and its focused test together, and use `git commit -m "fix: integrate scheduled reflections"`. Do not stage unrelated files.

- [ ] **Step 5: Push and monitor the exact commit**

```bash
git push origin main
gh run list --commit "$(git rev-parse HEAD)" --limit 5
```

Watch the matching run to completion and report browser, focused tests, lint, typecheck/build, CI, and deploy separately.

## Plan self-review

- Spec coverage: Tasks 1 and 4 cover persisted 10 PM daily/weekly snapshots and cutoff; Task 5 covers Journal placement; Task 2 removes live Today narration; Task 7 covers one bell feed; Task 6 covers two-row Progress history; Task 8 covers browser/CI verification.
- Dependency check: only Task 1 writes a migration; Task 4 relies on Tasks 1 and 7’s notification creator; Tasks 5–7 rely on the declared API contracts; Task 8 runs after all merges.
- Scope check: no generic content model, trend charts, dependency additions, or reflection duplication on Today.
