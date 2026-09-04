# Mental Health Focus Revamp Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Mental Health the selected-day evidence, coaching, and two-week focus-analysis surface while reducing Planner wellbeing content to the shared focus summary and anonymous timeline markers.

**Architecture:** Extend the mental domain read path with one `FocusOverviewResponse` assembled from the existing focus dashboard, wellbeing summary, active text guidelines, habits, and coach trend/signal primitives. `compute_day` consumes only the overview's `focus_summary` while retaining the existing `digital_wellbeing.segments` for `PlannerDistractionOverlay`; the browser gets no duplicate TypeScript metric calculation.

**Tech Stack:** FastAPI, SQLAlchemy async, Pydantic, React, TypeScript, TanStack Query, Tailwind CSS, Vitest, pytest.

## Global Constraints

- Do not add database tables, an ingestion path, a charting dependency, or a generic guideline-evaluation framework.
- Keep focus work in `/mental-health`'s existing Focus tab; leave the Issues tab unchanged.
- Count only planner `focus` and `task` blocks as planned focus work.
- `required_focus_minutes` is the highest active, selected-date-applicable explicit daily focus/deep-work duration target, or `null`.
- Generic text guidelines always show `Awaiting evidence`; never reuse Planner's LLM generic-guideline evaluation here.
- Preserve `PlannerDistractionOverlay` as anonymous, non-interactive (`pointer-events-none`) timeline data.
- Planner must not receive or render source names, opens, source rankings, titles, or day-wide distraction totals.
- Reuse existing wellbeing source normalization, including the merged YouTube web/Android bucket behavior.
- Preserve the warm, card-first Mental Health and Planner styling; status is expressed with words as well as color.

---

## File Structure

- Modify `backend/app/domains/mental/schemas.py`: replace the split dashboard/coach page contract with the focused overview, guideline evidence, day-distraction, and trend schemas.
- Modify `backend/app/domains/mental/service.py`: add the narrow focus-target parser and assemble selected-day summary, source-normalized day distractions, habits, and guideline evidence.
- Modify `backend/app/domains/mental/coach_service.py`: make the existing trend/signal assembly operate for a requested end date and return the fields required by the overview.
- Modify `backend/app/domains/mental/router.py`: add `GET /api/mental/focus-overview?date=&weeks=`, retaining the old dashboard and coach endpoints until their callers are migrated.
- Modify `backend/app/domains/planner/schemas.py` and `backend/app/domains/planner/compute_day.py`: expose `digital_wellbeing.segments`, `focus_block_compliance`, and the compact `focus_summary`, without planner source-detail fields.
- Modify `backend/tests/domains/test_mental.py`, `backend/tests/domains/test_focus_coach.py`, and `backend/tests/test_day_planner.py`: cover parser/assembly, no-history coaching, and the narrowed Planner API contract.
- Modify `frontend/src/types/api.ts`, `frontend/src/api/mental.ts`, and `frontend/src/hooks/useMentalFocusDashboard.ts`: use one overview type, request, and cache key for the Focus tab.
- Modify `frontend/src/components/MentalFocusDashboard.tsx`: render selected-day evidence, habits, guideline evidence, coaching, and compact progress in that exact order.
- Modify `frontend/src/pages/MentalHealth.tsx`: own the date query parameter/navigation and render the overview dashboard in the Focus tab.
- Modify `frontend/src/components/DigitalWellbeingRailCard.tsx`: turn it into the compact `Focus today` Planner card.
- Modify `frontend/src/__tests__/components/MentalFocusDashboard.test.tsx`, `frontend/src/__tests__/pages/MentalHealth.test.tsx`, `frontend/src/__tests__/components/DigitalWellbeingRailCard.test.tsx`, and `frontend/src/__tests__/pages/Planner.test.tsx`: verify information ownership, ordering, empty states, and Planner exclusions.

### Task 1: Define and test the focused backend contracts

**Files:**
- Modify: `backend/app/domains/mental/schemas.py:80-164`
- Modify: `backend/app/domains/mental/service.py:280-365`
- Test: `backend/tests/domains/test_mental.py`

**Interfaces:**
- Produces: `parse_daily_focus_target(text: str) -> int | None`
- Produces: `FocusSummary(required_focus_minutes: int | None, today_focus_minutes: int, in_block_distraction_minutes: int, blocks: list[FocusOverviewBlock])`
- Produces: `FocusGuidelineEvidence(id: str, text: str, status: Literal["on_track", "behind", "awaiting_evidence"], detail: str)`
- Produces: `FocusOverviewResponse` fields `date`, `focus_summary`, `day_distractions`, `guidelines`, `habits`, `progress`, and `coaching`.

- [ ] **Step 1: Write failing parser and selected-day evidence tests**

  Add these cases to `backend/tests/domains/test_mental.py` using active `Guideline` rows and the existing authenticated client fixture:

  ```python
  @pytest.mark.parametrize(
      ("text", "expected"),
      [
          ("Focus for 4 hours a day", 240),
          ("4h of deep work daily", 240),
          ("Do 120 minutes focused work per day", 120),
          ("Be more focused", None),
          ("Exercise for 45 minutes daily", None),
      ],
  )
  def test_parse_daily_focus_target(text, expected):
      assert parse_daily_focus_target(text) == expected

  async def test_focus_overview_uses_highest_applicable_target_and_evidence(client, headers, db, user):
      # Seed 2h and 4h active Monday guidelines plus one inactive and one generic rule.
      body = (await client.get("/api/mental/focus-overview?date=2026-07-27", headers=headers)).json()
      assert body["focus_summary"]["required_focus_minutes"] == 240
      assert {item["status"] for item in body["guidelines"]} == {"behind", "awaiting_evidence"}
      assert next(item for item in body["guidelines"] if item["status"] == "behind")["detail"] == "4h remaining"
  ```

- [ ] **Step 2: Run the focused test to verify it fails**

  Run: `cd backend && uv run pytest tests/domains/test_mental.py -k 'parse_daily_focus_target or focus_overview_uses_highest' -q`

  Expected: FAIL because `parse_daily_focus_target` and `/api/mental/focus-overview` do not exist.

- [ ] **Step 3: Add narrow parsing and response schemas**

  In `backend/app/domains/mental/service.py`, add a compiled case-insensitive regex that requires both a duration and a focus/deep-work phrase. It must return minutes only for hour (`4h`, `4 hours`) or minute (`120m`, `120 minutes`) quantities with `daily`, `a day`, or `per day`; all other text returns `None`:

  ```python
  _DAILY_FOCUS_TARGET_RE = re.compile(
      r"(?=.*\\b(?:focus(?:ed)?|deep work)\\b)(?=.*\\b(?:daily|a day|per day)\\b)"
      r".*?\\b(?P<amount>\\d+)\\s*(?P<unit>h(?:ours?)?|m(?:in(?:ute)?s?)?)\\b",
      re.IGNORECASE,
  )

  def parse_daily_focus_target(text: str) -> int | None:
      match = _DAILY_FOCUS_TARGET_RE.search(text)
      if match is None:
          return None
      amount = int(match["amount"])
      return amount * 60 if match["unit"].lower().startswith("h") else amount
  ```

  In `schemas.py`, define the new response names above. Use `status: Literal["on_track", "behind", "awaiting_evidence"]`, a `detail: str`, and `FocusOverviewBlock(status: Literal["clean", "distracted"], distraction_minutes: int)`; do not expose a block source name or opens.

- [ ] **Step 4: Assemble the selected-day focus summary and evidence**

  Refactor `get_focus_dashboard`'s shared calculations into `get_focus_summary(db, user_id, day) -> dict` without changing the existing dashboard endpoint yet. Compute `today_focus_minutes` as the existing clamped block duration plus confirmed/pending-review manual focus logs. Convert wellbeing compliance to `clean`/`distracted` and sum only its overlap seconds for `in_block_distraction_minutes`.

  Add `list_focus_guideline_evidence(db, user_id, day, actual_minutes) -> tuple[int | None, list[dict]]`: filter `list_guidelines(..., status="active")` with the existing `dow_mask` weekday check, choose `max(recognized_targets, default=None)`, and emit every applicable guideline. Its rule is:

  ```python
  status = "awaiting_evidence"
  detail = "Awaiting evidence"
  if target is not None:
      remaining = max(0, target - actual_minutes)
      status = "on_track" if remaining == 0 else "behind"
      detail = "Target met" if remaining == 0 else f"{remaining}m remaining"
  ```

  Return the chosen target in `focus_summary`; do not write parsed target metadata to `Guideline`.

- [ ] **Step 5: Run focused backend tests**

  Run: `cd backend && uv run pytest tests/domains/test_mental.py -k 'parse_daily_focus_target or focus_overview_uses_highest' -q`

  Expected: PASS.

- [ ] **Step 6: Commit the contract layer**

  ```bash
  git add backend/app/domains/mental/service.py backend/app/domains/mental/schemas.py backend/tests/domains/test_mental.py
  git commit -m "feat: add shared focus summary evidence"
  ```

### Task 2: Assemble one overview API from day data and multi-day evidence

**Files:**
- Modify: `backend/app/domains/mental/service.py`
- Modify: `backend/app/domains/mental/coach_service.py:107-270`
- Modify: `backend/app/domains/mental/router.py:182-197`
- Test: `backend/tests/domains/test_mental.py`
- Test: `backend/tests/domains/test_focus_coach.py`

**Interfaces:**
- Consumes: `get_focus_summary(...)`, `list_focus_guideline_evidence(...)`, existing `wellbeing_summary(...)`, and focus habit completion state.
- Produces: `get_focus_overview(db, user_id, day, weeks=2) -> dict` and `GET /api/mental/focus-overview`.
- Produces: `compute_trend(db, user_id, start, end)` days with `required_focus_minutes`, `in_block_distraction_minutes`, `day_distraction_minutes`, and `opens`.

- [ ] **Step 1: Write failing overview integration tests**

  Add tests that call the new endpoint and assert the response is one coherent selected-date read:

  ```python
  async def test_focus_overview_separates_in_block_and_day_wide_distraction(client, headers):
      body = (await client.get("/api/mental/focus-overview?date=2026-07-28&weeks=2", headers=headers)).json()
      assert body["focus_summary"]["in_block_distraction_minutes"] == 18
      assert body["day_distractions"]["minutes"] == 49
      assert body["day_distractions"]["sources"][0] == {
          "label": "YouTube", "opens": 21, "active_minutes": 31
      }
      assert body["focus_summary"]["blocks"][0]["status"] == "distracted"
      assert "top_distraction" not in body["focus_summary"]["blocks"][0]

  async def test_focus_overview_has_no_history_fallback(client, headers):
      body = (await client.get("/api/mental/focus-overview?date=2026-07-28", headers=headers)).json()
      assert body["coaching"] == []
      assert body["progress"]["has_history"] is False
  ```

- [ ] **Step 2: Run the focused tests to verify they fail**

  Run: `cd backend && uv run pytest tests/domains/test_mental.py tests/domains/test_focus_coach.py -k 'focus_overview' -q`

  Expected: FAIL with `404` or missing overview fields.

- [ ] **Step 3: Parameterize the existing coach primitives by the selected window**

  Change `get_focus_coach` to accept `end: date | None = None` and use `end or await user_today(...)`. It must pass that end day to `compute_trend`, signal detectors, and the drill-in. Extend `FocusTrendDay` with integer fields `required_focus_minutes: int | None`, `in_block_distraction_minutes: int`, and `day_distraction_minutes: int`; fill them from `get_focus_summary` and that day's `wellbeing_summary` result.

  Keep the existing `suggestions[:3]` behavior and required `evidence` text. Add `has_history` to the trend/overview progress based on at least two tracked days with any focus or wellbeing data; with less history, do not fabricate a signal.

- [ ] **Step 4: Add the overview assembler and route**

  Implement `get_focus_overview` in `mental/service.py` as one server-side assembly:

  ```python
  async def get_focus_overview(db: AsyncSession, user_id: str, day: date, *, weeks: int = 2) -> dict:
      focus_summary = await get_focus_summary(db, user_id, day)
      target, guidelines = await list_focus_guideline_evidence(
          db, user_id, day, focus_summary["today_focus_minutes"]
      )
      focus_summary["required_focus_minutes"] = target
      day_wellbeing = await wellbeing_summary(db, user_id, day, day)
      coach = await get_focus_coach(db, user_id, weeks=weeks, end=day)
      return {"date": day, "focus_summary": focus_summary, "day_distractions": ..., "guidelines": guidelines, "habits": ..., "progress": coach.trend.model_dump(), "coaching": coach.suggestions}
  ```

  Build `day_distractions` from the selected-day wellbeing totals, normalized `by_domain`, `segments`, and `by_hour`; it owns `minutes`, `opens`, `sources`, `segments`, and `by_hour`. Add `@router.get("/focus-overview", response_model=FocusOverviewResponse)` with `date: Date` and `weeks: int = Query(default=2, ge=1, le=8)`. Keep `/focus-dashboard` and `/focus-coach` temporarily for compatibility; no frontend call remains after Task 4.

- [ ] **Step 5: Run the overview and regression tests**

  Run: `cd backend && uv run pytest tests/domains/test_mental.py tests/domains/test_focus_coach.py -q`

  Expected: PASS, including the existing YouTube normalization regression.

- [ ] **Step 6: Commit the overview endpoint**

  ```bash
  git add backend/app/domains/mental/service.py backend/app/domains/mental/coach_service.py backend/app/domains/mental/router.py backend/app/domains/mental/schemas.py backend/tests/domains/test_mental.py backend/tests/domains/test_focus_coach.py
  git commit -m "feat: add mental focus overview"
  ```

### Task 3: Narrow the Planner API and rail to shared focus-only data

**Files:**
- Modify: `backend/app/domains/planner/schemas.py:180-210`
- Modify: `backend/app/domains/planner/compute_day.py:38-75`
- Modify: `frontend/src/types/api.ts:990-1028`
- Modify: `frontend/src/components/DigitalWellbeingRailCard.tsx`
- Test: `backend/tests/test_day_planner.py`
- Test: `frontend/src/__tests__/components/DigitalWellbeingRailCard.test.tsx`
- Test: `frontend/src/__tests__/components/PlannerDistractionOverlay.test.tsx`

**Interfaces:**
- Consumes: `get_focus_summary(db, user_id, d)` and planner-day anonymous segments.
- Produces: `DayPlan.digital_wellbeing = {segments, focus_block_compliance, focus_summary}`.
- Produces: `DigitalWellbeingRailCard` with only Required focus, Today focus, Distracted in focus, and per-block statuses.

- [ ] **Step 1: Write failing contract and UI exclusion tests**

  Add a backend assertion that a `GET /api/planner/day?date=...` response contains `segments`, `focus_block_compliance`, and `focus_summary`, and does not contain `totals` or `top_distractions`. Add the UI test:

  ```tsx
  render(<DigitalWellbeingRailCard digitalWellbeing={fixture} />);
  expect(screen.getByText("Required focus")).toBeVisible();
  expect(screen.getByText("Today focus")).toBeVisible();
  expect(screen.getByText("Distracted in focus")).toBeVisible();
  expect(screen.getByText("18m distracted")).toBeVisible();
  expect(screen.queryByText(/YouTube|opens|day-wide/i)).not.toBeInTheDocument();
  ```

- [ ] **Step 2: Run the focused tests to verify they fail**

  Run: `cd backend && uv run pytest tests/test_day_planner.py -q && cd ../frontend && npm test -- --run src/__tests__/components/DigitalWellbeingRailCard.test.tsx`

  Expected: FAIL because the current payload/card exposes totals and source detail.

- [ ] **Step 3: Replace Planner's detail payload with the shared summary**

  Define `PlannerFocusSummaryOut` with only `required_focus_minutes`, `today_focus_minutes`, `in_block_distraction_minutes`, and block `id`, `title`, `status`, `distraction_minutes`. Remove `totals` and `top_distractions` from `PlannerDayWellbeing` and `PlannerDigitalWellbeing`.

  In `compute_day`, continue calling `planner_day_wellbeing(...)` only for raw `segments` and compliance, then obtain `focus_summary = await get_focus_summary(db, user_id, d)`. Assign just those three fields to `DayPlan.digital_wellbeing`; do not import wellbeing storage/query details into Planner or recompute a minute total in TypeScript.

- [ ] **Step 4: Render the compact Planner card**

  Replace the current `DigitalWellbeingRailCard` content with four text-labelled values. Use `Not set` for a null target, `0m` for no in-block distraction, and optional compact block labels:

  ```tsx
  const status = block.status === "clean" ? "Clean" : `${minutesLabel(block.distraction_minutes)} distracted`;
  ```

  Keep its existing position in `ReasoningRail`; do not alter `TimeGrid` or `PlannerDistractionOverlay`.

- [ ] **Step 5: Run focused Planner checks**

  Run: `cd backend && uv run pytest tests/test_day_planner.py -q && cd ../frontend && npm test -- --run src/__tests__/components/DigitalWellbeingRailCard.test.tsx src/__tests__/components/PlannerDistractionOverlay.test.tsx src/__tests__/pages/Planner.test.tsx`

  Expected: PASS; the overlay test still proves `pointer-events-none` and anonymous rendering.

- [ ] **Step 6: Commit the Planner boundary**

  ```bash
  git add backend/app/domains/planner/schemas.py backend/app/domains/planner/compute_day.py backend/tests/test_day_planner.py frontend/src/types/api.ts frontend/src/components/DigitalWellbeingRailCard.tsx frontend/src/__tests__/components/DigitalWellbeingRailCard.test.tsx frontend/src/__tests__/components/PlannerDistractionOverlay.test.tsx frontend/src/__tests__/pages/Planner.test.tsx
  git commit -m "feat: show compact focus summary in planner"
  ```

### Task 4: Build the selected-date Mental Health Focus hierarchy

**Files:**
- Modify: `frontend/src/types/api.ts:380-460`
- Modify: `frontend/src/api/mental.ts`
- Modify: `frontend/src/hooks/useMentalFocusDashboard.ts`
- Modify: `frontend/src/components/MentalFocusDashboard.tsx`
- Modify: `frontend/src/pages/MentalHealth.tsx`
- Test: `frontend/src/__tests__/components/MentalFocusDashboard.test.tsx`
- Test: `frontend/src/__tests__/pages/MentalHealth.test.tsx`

**Interfaces:**
- Consumes: `GET /api/mental/focus-overview?date=YYYY-MM-DD&weeks=2`.
- Produces: `useMentalFocusOverview(date, weeks)` and a Mental Health Focus UI ordered day evidence, coaching, then progress.

- [ ] **Step 1: Write failing page-order and ownership tests**

  Replace the Focus coach mock with a `getMentalFocusOverview` mock. Test the selected date and semantic section order:

  ```tsx
  renderPage("/mental-health?date=2026-07-27");
  expect(await screen.findByRole("heading", { name: "Focus today" })).toBeVisible();
  expect(screen.getByRole("heading", { name: "Coaching" })).toBeVisible();
  expect(screen.getByRole("heading", { name: "Progress" })).toBeVisible();
  const text = document.body.textContent ?? "";
  expect(text.indexOf("Focus today")).toBeLessThan(text.indexOf("Coaching"));
  expect(text.indexOf("Coaching")).toBeLessThan(text.indexOf("Progress"));
  expect(screen.getByText("YouTube")).toBeVisible();
  ```

  Add component cases for `Awaiting evidence`, no wellbeing data, no planned blocks with manual focus, no history, and retry on query error.

- [ ] **Step 2: Run the focused frontend tests to verify they fail**

  Run: `cd frontend && npm test -- --run src/__tests__/components/MentalFocusDashboard.test.tsx src/__tests__/pages/MentalHealth.test.tsx`

  Expected: FAIL because the current route renders only `FocusCoachDashboard` without date navigation or overview day evidence.

- [ ] **Step 3: Replace the split client contract with the overview query**

  In `types/api.ts`, define `MentalFocusOverview` exactly matching Task 2. In `api/mental.ts` add:

  ```ts
  export async function getMentalFocusOverview(date: string, weeks = 2): Promise<MentalFocusOverview> {
    const res = await api.get<MentalFocusOverview>("/mental/focus-overview", { params: { date, weeks } });
    return res.data;
  }
  ```

  Rename the query key to `['mental', 'focus-overview', date, weeks]`; all habit mutation successes invalidate the overview prefix for the selected date. Delete `api/focusCoach.ts` and `hooks/useFocusCoach.ts` only after `rg 'useFocusCoach|getFocusCoach|FocusCoachDashboard' frontend/src` has no production callers.

- [ ] **Step 4: Render evidence first, then grounded coaching, then progress**

  Make `MentalFocusDashboard` accept `date` and render these sections in literal DOM order:

  1. `Focus today`: Required focus, Today focus, Distracted in focus cards; source-free focus/task blocks with planned/focused durations and `Clean` or `Xm distracted`; day-wide distraction total/open count, normalized source rows, and accessible textual by-hour/segment summary; guideline rows with `/guidelines` link; existing editable habits.
  2. `Coaching`: at most three `coaching` cards, each showing its `evidence`. When `progress.has_history` is false, render `Not enough history yet to identify a trend.`
  3. `Progress`: simple CSS bars/cards for daily actual focus against target, in-block distraction, day-wide distraction/open count, recurring top sources, and existing follow-through/plan-vs-reality totals. Use `aria-label`, visible labels, and text values; no chart library.

  Use the query's `refetch` for a visible `Retry` button on `isError`. For no wellbeing data show `No passive distraction data for this day.` while leaving focus blocks and habits visible. For a future date leave metrics at the API-provided empty values and omit any inferred coaching.

- [ ] **Step 5: Add date navigation at the route boundary**

  In `MentalHealth.tsx`, use the existing `todayLocalIso`, URL query approach from `Fitness.tsx`, and a native `<input type="date">` capped at today. Invalid/future `date` query values resolve to today; selecting today removes the query parameter. Pass the selected ISO day to `MentalFocusDashboard`; keep all Issues-tab behavior unchanged.

- [ ] **Step 6: Run frontend tests**

  Run: `cd frontend && npm test -- --run src/__tests__/components/MentalFocusDashboard.test.tsx src/__tests__/pages/MentalHealth.test.tsx`

  Expected: PASS, including day-data/coaching/progress order and source detail only in Mental Health.

- [ ] **Step 7: Commit the Mental Health UI**

  ```bash
  git add frontend/src/types/api.ts frontend/src/api/mental.ts frontend/src/hooks/useMentalFocusDashboard.ts frontend/src/components/MentalFocusDashboard.tsx frontend/src/pages/MentalHealth.tsx frontend/src/__tests__/components/MentalFocusDashboard.test.tsx frontend/src/__tests__/pages/MentalHealth.test.tsx
  git rm frontend/src/api/focusCoach.ts frontend/src/hooks/useFocusCoach.ts frontend/src/components/FocusCoachDashboard.tsx frontend/src/__tests__/components/FocusCoachDashboard.test.tsx
  git commit -m "feat: revamp mental health focus view"
  ```

### Task 5: Validate the full change and browser behavior

**Files:**
- Modify only test files identified by actual failures from the commands below.

**Interfaces:**
- Verifies: the backend overview and narrowed DayPlan response, Mental Health selected-date experience, Planner compact card, and unaffected anonymous marker editing behavior.

- [ ] **Step 1: Run backend quality and test checks**

  Run:

  ```bash
  cd backend && uv run ruff check . && uv run ruff format . && uv run pytest tests/domains/test_mental.py tests/domains/test_focus_coach.py tests/test_day_planner.py tests/test_wellbeing_summary.py -q
  ```

  Expected: all commands exit `0`. Fix only revamp-caused failures, rerun the exact failing test, then rerun this command.

- [ ] **Step 2: Run frontend quality, type, and focused regression checks**

  Run:

  ```bash
  cd frontend && npm run lint && npm run typecheck && npm test -- --run src/__tests__/components/MentalFocusDashboard.test.tsx src/__tests__/pages/MentalHealth.test.tsx src/__tests__/components/DigitalWellbeingRailCard.test.tsx src/__tests__/components/PlannerDistractionOverlay.test.tsx src/__tests__/pages/Planner.test.tsx
  ```

  Expected: all commands exit `0`.

- [ ] **Step 3: Verify both routes in an authenticated local browser**

  Follow `local-browser-testing` for the existing test account, beginning at `/login`; do not retain credentials or authorization headers. Verify:

  - `/planner`: anonymous timeline markers are still visible, card has only the three metrics plus block status, editing a slot still works, and no source/open/day-wide string is rendered.
  - `/mental-health`: date input changes the URL/data, source rows and day-wide totals appear, generic guidelines say `Awaiting evidence`, coaching carries evidence or the no-history copy, and narrow viewport retains readable labels.

- [ ] **Step 4: Run the complete frontend suite**

  Run: `cd frontend && npm test -- --run`

  Expected: PASS. Treat fixture/type failures caused by the changed `DayPlan.digital_wellbeing` shape as part of this task; do not report focused checks as a full-suite result.

- [ ] **Step 5: Commit validation repairs if needed**

  ```bash
  git status --short
  git add <only-files-fixed-during-validation>
  git commit -m "test: cover focus revamp regressions"
  ```

## Self-review

- Spec coverage: Tasks 1–2 establish the single read model, narrow target parser/max selection, evidence-first guideline statuses, source-normalized day analysis, and multi-day grounded coaching. Task 3 preserves only anonymous marker data plus the shared summary in Planner. Task 4 implements selected-date Mental Health ordering, habits, source ownership, charts without a library, empty/error/future states, and accessibility. Task 5 performs stated backend, frontend, and authenticated-browser verification.
- Intentional exclusions: no schema migration, new ingestion pipeline, LLM target parsing, generic guideline evaluator, duplicate guideline editor, or analytics route is planned because existing data/contracts cover V1.
- Type consistency: frontend uses `MentalFocusOverview`; server route, hook cache key, and component all use `focus-overview`. Planner receives `focus_summary` rather than the overview, preventing source-detail leakage.
