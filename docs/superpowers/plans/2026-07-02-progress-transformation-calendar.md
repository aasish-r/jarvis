# Progress Transformation Calendar Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the `/progress` placeholder with a month-view transformation calendar for one active parent goal, backed by a single backend read model that merges goal progress, linked task evidence, planner signals, and mental-focus data.

**Architecture:** Add a dedicated `progress` backend domain that builds one inspectable read model for a selected parent goal and date window. Keep the browser thin: fetch the calendar payload, render a single month grid, and open a compact popover for day evidence. Do not compute day scoring in the frontend.

**Tech Stack:** FastAPI, SQLAlchemy async, Pydantic, React 19, TypeScript, TanStack Query, Tailwind CSS v4, Vitest, pytest.

---

## File Structure

- Create: `backend/app/domains/progress/__init__.py`
- Create: `backend/app/domains/progress/router.py`
- Create: `backend/app/domains/progress/schemas.py`
- Create: `backend/app/domains/progress/service.py`
- Modify: `backend/app/main.py`
- Create: `backend/tests/domains/test_progress_calendar.py`
- Create: `frontend/src/api/progress.ts`
- Create: `frontend/src/lib/progressCalendar.ts`
- Create: `frontend/src/components/ProgressTransformationCalendar.tsx`
- Create: `frontend/src/components/ProgressDayPopover.tsx`
- Modify: `frontend/src/pages/Progress.tsx`
- Modify: `frontend/src/types/api.ts`
- Create: `frontend/src/__tests__/lib/progressCalendar.test.ts`
- Create: `frontend/src/__tests__/components/ProgressTransformationCalendar.test.tsx`
- Create: `frontend/src/__tests__/pages/Progress.test.tsx`

---

### Task 1: Backend Transformation Calendar Read Model

**Files:**
- Create: `backend/app/domains/progress/__init__.py`
- Create: `backend/app/domains/progress/schemas.py`
- Create: `backend/app/domains/progress/service.py`
- Create: `backend/app/domains/progress/router.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/domains/test_progress_calendar.py`

**Interfaces:**
- Produces `GET /api/progress/transformation-calendar?goal_id=<id>&start=YYYY-MM-DD&end=YYYY-MM-DD`
- Returns a stable empty-state payload when there is no eligible parent goal
- Returns `goal`, `fronts`, `summary`, `days`, `weekly_wins`, and `recovery_notes`

- [ ] **Step 1: Write the failing backend tests**

Create `backend/tests/domains/test_progress_calendar.py` with the core contract checks:

```python
@pytest.fixture
async def auth_and_calendar_seed(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "progress@example.com", "password": "secret123", "name": "Test"},  # pragma: allowlist secret
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    parent = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Become unrecognisable in 6 months", "category": "transformation"},
    )
    child = await client.post(
        "/api/goals",
        headers=headers,
        json={
            "name": "Weight reduction",
            "category": "body",
            "parent_goal_id": parent.json()["id"],
        },
    )
    await client.post(
        f"/api/goals/{child.json()['id']}/progress",
        headers=headers,
        json={"note": "Scale moved and the run felt clean", "sentiment": 5, "date": "2026-07-02"},
    )
    return headers, parent.json()["id"]


async def test_transformation_calendar_empty_state(client, auth_headers):
    res = await client.get("/api/progress/transformation-calendar", headers=auth_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["goal"] is None
    assert body["fronts"] == []
    assert body["days"] == []
    assert body["weekly_wins"] == []


async def test_transformation_calendar_blanks_future_days(client, auth_headers):
    body = (
        await client.get(
            "/api/progress/transformation-calendar?start=2099-07-01&end=2099-07-31",
            headers=auth_headers,
        )
    ).json()
    assert body["days"]
    assert all(day["front_ids"] == [] for day in body["days"])
    assert all(day["day_type"] is None for day in body["days"])


async def test_transformation_calendar_uses_parent_goal_and_evidence(
    client, auth_and_calendar_seed
):
    headers, goal_id = auth_and_calendar_seed
    body = (
        await client.get(
            f"/api/progress/transformation-calendar?goal_id={goal_id}&start=2026-07-01&end=2026-07-31",
            headers=headers,
        )
    ).json()
    assert body["goal"]["name"] == "Become unrecognisable in 6 months"
    assert body["fronts"][0]["icon"] in {"dumbbell", "briefcase", "target", "book", "wallet", "flag"}
    assert any(day["quality"]["goal_evidence"] for day in body["days"])
```

- [ ] **Step 2: Run the test to confirm the endpoint does not exist yet**

Run:

```bash
cd backend && venv/bin/pytest tests/domains/test_progress_calendar.py -q
```

Expected: fail with `404` on `/api/progress/transformation-calendar` or missing schema/service symbols.

- [ ] **Step 3: Add the backend read model**

Implement `backend/app/domains/progress/service.py` with a single async entrypoint that:

```python
async def get_transformation_calendar(
    db: AsyncSession,
    user_id: str,
    *,
    goal_id: str | None,
    start: date,
    end: date,
) -> TransformationCalendarResponse:
    goal = await resolve_selected_parent_goal(db, user_id, goal_id=goal_id)
    if goal is None:
        return build_empty_transformation_calendar(start, end)
    return await build_transformation_calendar(db, user_id, goal=goal, start=start, end=end)
```

Keep the implementation boring and inspectable:

```python
1. resolve the selected parent goal or return the empty payload
2. load active child goals for fronts and icon mapping
3. load goal_progress, completed goal-linked tasks, planner slots, and mental focus summary rows for the date window
4. derive per-day booleans, day type, captions, weekly wins, and recovery notes
5. blank future dates instead of projecting anything
```

Use the existing data already in the repo:

- `backend/app/domains/goals/models.py` for parent/child goals and `goal_progress`
- `backend/app/domains/tasks/models.py` for completed goal-linked tasks
- `backend/app/domains/planner/models.py` for slot/task links
- `backend/app/domains/planner/service.py` for slot lookup by day
- `backend/app/domains/mental/service.py` for focus dashboard evidence
- `backend/app/domains/wellbeing/service.py` through the mental service, not directly from the frontend

Add `backend/app/domains/progress/schemas.py` for the response contract:

```python
class ProgressGoal(BaseModel):
    id: str
    name: str
    start_date: date
    deadline: date | None = None


class ProgressFront(BaseModel):
    id: str
    name: str
    icon: str


class ProgressSummary(BaseModel):
    days_with_proof: int
    multi_front_days: int
    recovery_days: int
    protected_focus_minutes: int


class ProgressWin(BaseModel):
    front_id: str
    title: str
    body: str


class ProgressRecoveryNote(BaseModel):
    date: date
    body: str


class ProgressDayQuality(BaseModel):
    goal_evidence: bool
    plan_integrity: bool
    focus_depth: bool
    recovery: bool


class ProgressDay(BaseModel):
    date: date
    front_ids: list[str]
    day_type: Literal["build", "deep", "recover", "maintain"] | None = None
    quality: ProgressDayQuality
    caption: str | None = None
    wins: list[str]
    challenge: str | None = None


class TransformationCalendarResponse(BaseModel):
    goal: ProgressGoal | None
    fronts: list[ProgressFront]
    summary: ProgressSummary
    days: list[ProgressDay]
    weekly_wins: list[ProgressWin]
    recovery_notes: list[ProgressRecoveryNote]
```

Add `backend/app/domains/progress/router.py` and register it in `backend/app/main.py`:

```python
router = APIRouter(prefix="/api/progress", tags=["progress"])

@router.get("/transformation-calendar", response_model=TransformationCalendarResponse)
async def transformation_calendar_route(
    goal_id: str | None = Query(default=None),
    start: Date = Query(...),
    end: Date = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await get_transformation_calendar(
        db,
        current_user.id,
        goal_id=goal_id,
        start=start,
        end=end,
    )
```

- [ ] **Step 4: Make the route pass the tests**

Implement the smallest scoring rules that match the spec:

```python
goal_evidence = bool(goal_progress or completed_tasks or planner_links or focus_minutes)
plan_integrity = bool(linked_completed_tasks or clean_focus_blocks)
focus_depth = planned_focus_minutes > 0 and distraction_leakage is low
recovery = real proof after a gap, a low-integrity day, or a high-distraction day
```

Do not invent projection. If a date is after `end` or in the future window, leave it blank.

- [ ] **Step 5: Re-run backend tests**

Run:

```bash
cd backend && venv/bin/pytest tests/domains/test_progress_calendar.py tests/domains/test_mental.py -q
```

Expected: pass, including the existing mental focus dashboard coverage.

- [ ] **Step 6: Commit the backend slice**

```bash
git add backend/app/domains/progress backend/app/main.py backend/tests/domains/test_progress_calendar.py
git commit -m "feat: add transformation calendar read model"
```

---

### Task 2: Frontend Calendar Page And API Client

**Files:**
- Create: `frontend/src/api/progress.ts`
- Create: `frontend/src/lib/progressCalendar.ts`
- Create: `frontend/src/components/ProgressTransformationCalendar.tsx`
- Create: `frontend/src/components/ProgressDayPopover.tsx`
- Modify: `frontend/src/pages/Progress.tsx`
- Modify: `frontend/src/types/api.ts`
- Test: `frontend/src/__tests__/lib/progressCalendar.test.ts`
- Test: `frontend/src/__tests__/components/ProgressTransformationCalendar.test.tsx`
- Test: `frontend/src/__tests__/pages/Progress.test.tsx`

**Interfaces:**
- Loads the new calendar endpoint with month navigation
- Uses the existing goals list only for the parent-goal selector
- Keeps future dates blank
- Opens a compact popover with evidence, wins, and challenge text

- [ ] **Step 1: Write the failing frontend tests**

Create `frontend/src/__tests__/lib/progressCalendar.test.ts`:

```ts
it("builds a 6x7 month grid with leading blanks", () => {
  const grid = buildMonthGrid("2026-07-01");
  expect(grid).toHaveLength(42);
  expect(grid[0]).toBeNull();
});
```

Create `frontend/src/__tests__/components/ProgressTransformationCalendar.test.tsx`:

```tsx
it("renders day tiles, blank future dates, and a popover for evidence", async () => {
  const fixture: TransformationCalendarResponse = {
    goal: {
      id: "goal-1",
      name: "Become unrecognisable in 6 months",
      start_date: "2026-07-01",
      deadline: "2026-12-31",
    },
    fronts: [{ id: "front-1", name: "Weight reduction", icon: "dumbbell" }],
    summary: {
      days_with_proof: 1,
      multi_front_days: 1,
      recovery_days: 0,
      protected_focus_minutes: 90,
    },
    days: [
      {
        date: "2026-07-02",
        front_ids: ["front-1"],
        day_type: "build",
        quality: {
          goal_evidence: true,
          plan_integrity: true,
          focus_depth: true,
          recovery: false,
        },
        caption: "Protected focus block completed",
        wins: ["Protected focus block completed"],
        challenge: null,
      },
    ],
    weekly_wins: [
      {
        front_id: "front-1",
        title: "Protected focus block completed",
        body: "One body proof and one focus block.",
      },
    ],
    recovery_notes: [],
  };
  render(<ProgressTransformationCalendar response={fixture} />);
  expect(screen.getByText("Progress")).toBeInTheDocument();
  expect(screen.getByLabelText(/July 2026/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /July 2/i }));
  expect(await screen.findByText("Protected focus block completed")).toBeInTheDocument();
});
```

Create `frontend/src/__tests__/pages/Progress.test.tsx`:

```tsx
it("shows the empty state when no parent goal exists", async () => {
  vi.mocked(listGoals).mockResolvedValue([]);
  vi.mocked(getTransformationCalendar).mockResolvedValue({
    goal: null,
    fronts: [],
    summary: {
      days_with_proof: 0,
      multi_front_days: 0,
      recovery_days: 0,
      protected_focus_minutes: 0,
    },
    days: [],
    weekly_wins: [],
    recovery_notes: [],
  });
  render(<Progress />);
  expect(await screen.findByText(/Create one parent goal/i)).toBeInTheDocument();
});
```

- [ ] **Step 2: Run the tests to confirm they fail**

Run:

```bash
cd frontend && npm test -- --run src/__tests__/lib/progressCalendar.test.ts src/__tests__/components/ProgressTransformationCalendar.test.tsx src/__tests__/pages/Progress.test.tsx
```

Expected: fail because the new API, helper, and component do not exist yet.

- [ ] **Step 3: Add the frontend API and month helper**

Create `frontend/src/api/progress.ts` with one call:

```ts
export async function getTransformationCalendar(params: {
  goalId?: string | null;
  start: string;
  end: string;
}): Promise<TransformationCalendarResponse> {
  const res = await api.get<TransformationCalendarResponse>("/progress/transformation-calendar", {
    params: { goal_id: params.goalId ?? undefined, start: params.start, end: params.end },
  });
  return res.data;
}
```

Create `frontend/src/lib/progressCalendar.ts` with the minimum date helpers:

```ts
export function buildMonthGrid(monthIso: string): Array<string | null> {
  const [year, month] = monthIso.split("-").map(Number);
  const firstDay = new Date(Date.UTC(year, month - 1, 1));
  const monthLength = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const blanks = firstDay.getUTCDay();
  return [
    ...Array.from({ length: blanks }, () => null),
    ...Array.from({ length: monthLength }, (_, index) =>
      `${monthIso}-${String(index + 1).padStart(2, "0")}`,
    ),
  ].slice(0, 42);
}

export function monthWindow(monthIso: string): { start: string; end: string } {
  const [year, month] = monthIso.split("-").map(Number);
  const start = `${monthIso}-01`;
  const end = new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10);
  return { start, end };
}

export function isFutureDate(date: string, today: string): boolean {
  return date > today;
}
```

Add the new response types in `frontend/src/types/api.ts`:

```ts
export interface ProgressGoal {
  id: string;
  name: string;
  start_date: string;
  deadline: string | null;
}
export interface ProgressFront { id: string; name: string; icon: string; }
export interface ProgressDayQuality { goal_evidence: boolean; plan_integrity: boolean; focus_depth: boolean; recovery: boolean; }
export interface ProgressSummary {
  days_with_proof: number;
  multi_front_days: number;
  recovery_days: number;
  protected_focus_minutes: number;
}
export interface ProgressDay {
  date: string;
  front_ids: string[];
  day_type: "build" | "deep" | "recover" | "maintain" | null;
  quality: ProgressDayQuality;
  caption: string | null;
  wins: string[];
  challenge: string | null;
}
export interface ProgressWin { front_id: string; title: string; body: string; }
export interface ProgressRecoveryNote { date: string; body: string; }
export interface TransformationCalendarResponse {
  goal: ProgressGoal | null;
  fronts: ProgressFront[];
  summary: ProgressSummary;
  days: ProgressDay[];
  weekly_wins: ProgressWin[];
  recovery_notes: ProgressRecoveryNote[];
}
```

- [ ] **Step 4: Build the page and popover**

Rewrite `frontend/src/pages/Progress.tsx` to:

```tsx
1. fetch parent goals with the existing `listGoals()`
2. choose the active parent goal with children as the default selection
3. fetch `/progress/transformation-calendar` for the selected goal and visible month
4. render a month grid with icon marks, four quality bars, and compact day badges
5. open `ProgressDayPopover` on tile click
6. keep the warm Jarvis styling: narrow width, serif heading, subtle borders, restrained gold accent
```

Keep `ProgressDayPopover.tsx` small:

```tsx
<div className="absolute z-40 w-72 rounded-lg border border-border-default bg-bg-card p-3 shadow-lg">
  <p className="font-serif text-sm">{day.caption}</p>
  <ul>{day.wins.map((win) => <li key={win}>{win}</li>)}</ul>
  {day.challenge && <p>{day.challenge}</p>}
</div>
```

Use tiny inline SVG marks or plain text glyphs for the icon map if the frontend still has no icon package; do not add a new dependency for V1.

- [ ] **Step 5: Re-run frontend tests**

Run:

```bash
cd frontend && npm test -- --run src/__tests__/lib/progressCalendar.test.ts src/__tests__/components/ProgressTransformationCalendar.test.tsx src/__tests__/pages/Progress.test.tsx
```

Expected: pass.

- [ ] **Step 6: Commit the frontend slice**

```bash
git add frontend/src/api/progress.ts frontend/src/lib/progressCalendar.ts frontend/src/components/ProgressTransformationCalendar.tsx frontend/src/components/ProgressDayPopover.tsx frontend/src/pages/Progress.tsx frontend/src/types/api.ts frontend/src/__tests__/lib/progressCalendar.test.ts frontend/src/__tests__/components/ProgressTransformationCalendar.test.tsx frontend/src/__tests__/pages/Progress.test.tsx
git commit -m "feat: render transformation calendar on progress page"
```

---

### Task 3: Final Verification And Cleanup

**Files:**
- Modify only if the backend/frontend tests expose a small mismatch in `backend/app/domains/progress/*` or `frontend/src/pages/Progress.tsx`

- [ ] **Step 1: Run the focused backend and frontend suites**

Run:

```bash
cd backend && venv/bin/pytest tests/domains/test_progress_calendar.py tests/domains/test_mental.py -q
cd frontend && npm test -- --run src/__tests__/lib/progressCalendar.test.ts src/__tests__/components/ProgressTransformationCalendar.test.tsx src/__tests__/pages/Progress.test.tsx
```

Expected: both suites pass without snapshot churn.

- [ ] **Step 2: Spot-check the API shape**

Make one manual request and confirm the response has no projected days:

```bash
curl -s \
  "http://127.0.0.1:8000/api/progress/transformation-calendar?start=2026-07-01&end=2026-07-31" \
  -H "Authorization: Bearer $TOKEN" | jq '.goal, .days[0], .weekly_wins'
```

Verify that future dates stay blank, the empty state is stable, and the response does not invent proof.

- [ ] **Step 3: Commit the final polish**

```bash
git status --short
git add backend frontend
git commit -m "feat: transformation calendar progress view"
```
