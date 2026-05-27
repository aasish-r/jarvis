# Roadmap

## Milestones

- [x] **v1.0 Calorie Editor** — Phases 1-4 (shipped 2026-05-20)
- [x] **v1.5 Wellbeing Sensor** — built fast-mode against `docs/superpowers/` (shipped 2026-05-21)
- [ ] **v2.0a Daily Planner — Planning Layer** — Phases 5-12 (in progress)

## Phases

<details>
<summary>v1.0 Calorie Editor (Phases 1-4) — SHIPPED 2026-05-20</summary>

- [x] Phase 1: Ingredient Editor UI (2/2 plans) — completed 2026-05-19
- [x] Phase 2: Unit Conversions & Food Library (2/2 plans) — completed 2026-05-19
- [x] Phase 3: AI Extraction Integration (1/1 plan) — completed 2026-05-19
- [x] Phase 4: Portion Math (5/5 plans) — completed 2026-05-20

</details>

### v2.0a Daily Planner — Planning Layer

- [x] **Phase 5: Timezone Foundation** — Add `users.timezone`, canonical `today(user_id)` helper, audit wellbeing rollups (completed 2026-05-21)
- [x] **Phase 6: Tasks UI (Board + List)** — Render board + list views over existing tasks backend with priority, scheduling, inline edit (completed 2026-05-23)
- [x] **Phase 7: Guidelines Domain** — `guidelines/` domain (time budgets + rules, soft/hard) + management UI (completed 2026-05-22)
- [x] **Phase 8: Google Calendar OAuth (Read-Only)** — OAuth connect, multi-calendar picker, refresh + reauth UX (completed 2026-05-22)
- [ ] **Phase 9: Planner Models + compute_day Boundary** — `time_blocks` table, `planner.compute_day()` single-boundary contract, manual slot CRUD
- [x] **Phase 10: Planner Page UI (Manual Mode)** — Day-view with time axis, drag-to-schedule, GCal overlay, Guidelines progress, three empty states (completed 2026-05-26)
- [x] **Phase 11: AI Day Planner + Validator + Proposal UI** — `ai/day_planner.py` LLM call + deterministic validator post-pass, plan-as-diff approval UI (completed 2026-05-26)
- [ ] **Phase 12: Telegram Day-Replan (Triage + Dispatcher)** — Triage layer + slot-action extractor + `planner/actions.py` dispatcher

## Phase Details

### Phase 5: Timezone Foundation

**Goal**: Establish a single source of truth for "today" in the Jarvis backend so every v2.0a-adjacent code path (planner, AI, wellbeing rollups, today-page widgets) honors the user's local day rather than the server's UTC day.
**Depends on**: Nothing (foundation)
**Requirements**: FOUND-01, FOUND-02, FOUND-03
**Success Criteria** (what must be TRUE — re-scoped per CONTEXT.md D-01: India-only, no Settings UI in this phase):

  1. User has a `timezone` field on their account (IANA name, NOT NULL DEFAULT `Asia/Kolkata`) — schema is future-proof for multi-region without further migration; no Settings UI in this phase.
  2. Every v2.0a "today"-bucket call site uses `today(db, user_id)` from `app/core/time.py` — not `date.today()` or `datetime.utcnow().date()`.
  3. Wellbeing rollups bucket correctly when the user's tz is non-UTC (regression test for `Asia/Kolkata` passes — IST is +5:30 from UTC, so every test is non-trivially non-UTC).

**Plans**: 3 plans
Plans:
**Wave 1**

- [x] 05-01-PLAN.md — Helper foundation: `users.timezone` column + `app/core/time.py::today()`/`day_bounds()` + Alembic migration + unit tests (FOUND-01, FOUND-02)

**Wave 2** *(blocked on Wave 1 completion)*

- [x] 05-02-PLAN.md — Wellbeing tz-aware rollups: refactor `_day_bounds()` to accept user_tz, data-migration revision recomputes historic rollups, FOUND-03 regression test (FOUND-03)
- [x] 05-03-PLAN.md — Refactor 12 user-facing "today" call sites (5 AI files + tasks service/router + 8 widgets) to use the helper (FOUND-02)

**Cross-cutting constraints:**

- JWT exp, audit timestamps, expires_at/revoked_at, completed_at, last_seen_at REMAIN UTC and are NOT touched (per D-09).

**UI hint**: no (Settings UI deferred per D-01)
**Needs research**: no
**Notes**: This phase MUST land before Phases 6-12 (PITFALLS #2 — project-killer). Plans 02 and 03 run in parallel after Plan 01 (Wave 1 → Wave 2).

### Phase 6: Tasks UI (Board + List)

**Goal**: User can prioritize, schedule, and edit tasks from a real Tasks page (board + list views) — completing the v1 Tasks-domain UI gap.
**Depends on**: Phase 5
**Requirements**: TASKS-01, TASKS-02, TASKS-03, TASKS-04, TASKS-05, TASKS-06, TASKS-07, TASKS-08
**Success Criteria** (what must be TRUE):

  1. User can switch between a board view (kanban grouped by priority lanes 1-5) and a list view (sortable by priority/due/scheduled/status) on the Tasks page.
  2. User can create a task inline with title/priority/due-date/goal-link, and edit any of those fields plus scheduled date, scheduled time, and estimated minutes inline.
  3. User can drag a task between priority lanes in the board view to change its priority, and mark a task complete from either view (completed tasks fade out rather than disappear).
  4. User can filter the list view by status (active/completed/all) and by goal.
  5. The Tasks UI is verified against paper.design tokens via Paper MCP before code lands.

**Plans**: 3 plans
Plans:
**Wave 1**

- [x] 06-01-PLAN.md — Foundation: extract pill primitives to `frontend/src/components/pills/`, add `useGoals` hook, add `GoalFilterBar` with URL-param state, switch `TaskBoard.sortFor()` to priority-dominant ordering across every column (TASKS-01, TASKS-05, TASKS-07)

**Wave 2** *(blocked on Wave 1 completion)*

- [x] 06-02-PLAN.md — `ClickToEditField` generic wrapper + `TaskDetailModal` click-to-edit on title and 6 metadata fields (priority, due, scheduled date/time, estimate, goal-link) with optimistic update + rollback + `QuickAddModal` goal-link dropdown (TASKS-03, TASKS-04)

**Wave 3** *(blocked on Wave 2 completion)*

- [x] 06-03-PLAN.md — Completion animations (Week-view slide-to-bottom via CSS `order`, Board-view fade-to-Done) + `--transition-completion` CSS token + paper.design conformance audit + BLOCKING UAT against ROADMAP success criteria 1..5 (TASKS-06, TASKS-08)

**UI hint**: yes
**Needs research**: no
**Notes**: TASKS-02 (list view) is deferred per CONTEXT D-02 — user explicitly does not want it; not needed for downstream phases. Week + Board cover all use cases. paper.design via Paper MCP consulted in Plan 03. Backend already exists; this is UI-only.

### Phase 7: Guidelines Domain

**Goal**: User can declare and manage time-budget Guidelines and rule Guidelines that the planner will honor at plan time.
**Depends on**: Phase 5
**Requirements**: GUIDE-01, GUIDE-02, GUIDE-03, GUIDE-04, GUIDE-06
**Success Criteria** (what must be TRUE):

  1. User can declare a time-budget Guideline (category + target minutes + period + dow_mask) from a Guidelines management page.
  2. User can declare a rule Guideline (no_meetings_before / no_meetings_after / protect_block + parameters + dow_mask) from the same page.
  3. User can mark each Guideline as soft (default, warning-only) or hard (blocker for AI plan generation).
  4. User can edit and delete Guidelines from the management page.
  5. Guidelines management UI is verified against paper.design tokens via Paper MCP before code lands.

**Plans**: 3 plans
Plans:
**Wave 1**

- [x] 07-01-PLAN.md — Backend domain: alembic migration + ORM model + Pydantic discriminated-union schemas + service + thin router + main.py registration + backend tests + frontend types (GUIDE-01, GUIDE-02, GUIDE-03, GUIDE-04)

**Wave 2** *(blocked on Wave 1 completion)*

- [x] 07-02-PLAN.md — Frontend Guidelines page + GuidelineModal + GuidelineCard + DowChipPicker + useGuidelines hook + API client + App.tsx route + vitest coverage (GUIDE-01, GUIDE-02, GUIDE-03, GUIDE-04)

**Wave 3** *(blocked on Wave 2 completion)*

- [x] 07-03-PLAN.md — Paper MCP token-conformance audit (D-18 surfaces 1..6) + BLOCKING UAT against Roadmap success criteria 1..5 (GUIDE-06)

**UI hint**: yes
**Needs research**: no
**Notes**: GUIDE-05 (planner inline surfacing) lives in Phase 10 with the planner page. paper.design via Paper MCP consulted in Plan 03 (UI-SPEC pre-validated against the sketch-findings-jarvis SKILL).

### Phase 8: Google Calendar OAuth (Read-Only)

**Goal**: User can connect a Google account and Jarvis can read their calendar(s) reliably, with explicit reauth UX when tokens die.
**Depends on**: Phase 5
**Requirements**: GCAL-01, GCAL-02, GCAL-03, GCAL-04, GCAL-05, GCAL-06, GCAL-07, GCAL-08
**Success Criteria** (what must be TRUE):

  1. User can connect their Google account from Settings via OAuth2 consent flow with `calendar.readonly` scope and disconnect at any time.
  2. User can see a list of their Google calendars and select which ones the planner should honor (multi-calendar picker).
  3. When OAuth refresh fails (`invalid_grant`, expiry, revocation), account status flips to `reauth_required` and any planner-adjacent surface shows a reconnect banner — the planner never silently shows an empty calendar.
  4. Cancelled events (`status=cancelled`) are excluded from planner constraints; all-day events (`date`-only) render as full-day blocks rather than ambiguous time-zoned events.
  5. GCal Settings UI surfaces (connect, calendar picker, reauth banner) are verified against paper.design tokens via Paper MCP before code lands.

**Plans**: 2-3
**UI hint**: yes
**Needs research**: yes
**Notes**: First OAuth integration in the project. PITFALLS #1 (silent token death) must be addressed via the `reauth_required` UI state. paper.design via Paper MCP must be consulted before coding.

### Phase 9: Planner Models + compute_day Boundary

**Goal**: `time_blocks` data model exists and `planner.compute_day(user_id, date) → DayPlan` is the single read-boundary every surface (Planner page, Today tile, Telegram replan, weekly summary) consumes.
**Depends on**: Phase 5, Phase 7, Phase 8
**Requirements**: PLAN-09
**Success Criteria** (what must be TRUE):

  1. New `time_blocks` table exists (with `user_id`, `task_id` nullable, `block_type`, `starts_at`, `ends_at`, `source`, `status`, `notes`) — does not overload `Task.scheduled_time`.
  2. `planner.compute_day(user_id, date)` returns a `DayPlan` dict that merges scheduled blocks, GCal events (read-only), Guidelines progress, and unscheduled tasks — mirroring v1.5 `wellbeing.summary()` boundary contract.
  3. Manual slot CRUD endpoints (`create_slot`, `update_slot`, `delete_slot`) write only to `time_blocks` and call `tasks.service.schedule_task(...)` for any task-domain mirror — no cross-domain writes.

**Plans**: 2 plans
Plans:
**Wave 1**

- [x] 09-01-PLAN.md — Foundation: migration, models, schemas, slot CRUD service + router, week_bounds, has_committed_block, tests (PLAN-09)

**Wave 2** *(blocked on Wave 1 completion)*

- [x] 09-02-PLAN.md — compute_day boundary function + GET /api/planner/day endpoint + comprehensive tests (PLAN-09)

**UI hint**: no
**Needs research**: no
**Notes**: Single-boundary contract is the keystone architectural decision (mirrors wellbeing.summary()). No frontend work in this phase.

### Phase 10: Planner Page UI (Manual Mode)

**Goal**: User can open a Planner page that shows their day on a time axis with GCal as read-only constraints, drag tasks to schedule them, and see Guidelines progress inline.
**Depends on**: Phase 6, Phase 9
**Requirements**: PLAN-01, PLAN-02, PLAN-03, PLAN-04, PLAN-05, PLAN-06, PLAN-07, PLAN-08, PLAN-10, GUIDE-05
**Success Criteria** (what must be TRUE):

  1. User can open a Planner page that shows today's time axis (00:00-24:00, configurable view range) with day-strip navigation to past or future days.
  2. User can drag an unscheduled task from a side panel onto a time slot (creates a `time_block`), resize a `time_block` by dragging its edge, move it to a new time slot, or delete it (returns the task to the unscheduled side panel without deleting the task).
  3. Planner page renders Google Calendar events as read-only blocks visually distinct from scheduled task blocks when GCal is connected.
  4. Planner page surfaces Guidelines inline — current daily progress against time budgets ("focus: 2.3h / 4h target") and rule violations ("3pm meeting violates 'no meetings after 2pm Friday'").
  5. When the planner page is empty, it shows three explicit empty states with CTAs: "Connect Google Calendar", "Schedule a task", and "Set up Guidelines" — never a sad blank grid.
  6. Planner UI is verified against paper.design tokens via Paper MCP, with mockups for the three empty states reviewed before code lands.

**Plans**: 5 plans
Plans:
**Wave 1**

- [x] 10-01-PLAN.md — Data layer foundation: DayPlan types, API module, useDayPlan/usePlannerSlots hooks, plannerPageStore, route wiring, AppShell conditional layout (PLAN-01, PLAN-07, PLAN-10)

**Wave 2** *(blocked on Wave 1 completion)*

- [x] 10-02-PLAN.md — Center column: TimeGrid (48 rows, hour labels, now-line, auto-scroll), TimeSlot droppables, GridBlock (task vs GCal differentiation), PlannerHeader with DateStrip (PLAN-01, PLAN-02, PLAN-07)
- [x] 10-03-PLAN.md — Side rails: TaskRail (urgency-tiered draggable chips, TimeBudgetBar), ReasoningRail (AI placeholder, GuidelinesProgress pinned at bottom) (PLAN-03, GUIDE-05)

**Wave 3** *(blocked on Wave 2 completion)*

- [x] 10-04-PLAN.md — Drag interactions: handleDragEnd (rail-to-grid create, grid-to-grid move), ResizeHandle (30-min snap), block delete with fly-back animation (PLAN-03, PLAN-04, PLAN-05, PLAN-06)
- [x] 10-05-PLAN.md — Empty states + backend extension: PlannerSetupCard (4-step checklist overlay), due_date on TaskSummaryOut, show_planner_setup setting, BLOCKING UAT (PLAN-08, PLAN-10)

**UI hint**: yes
**Needs research**: yes (completed — UI-SPEC + PATTERNS.md + sketch-findings-jarvis SKILL)
**Notes**: New layout pattern (vertical day rail / time-grid). PITFALLS #6 (empty cold-start) is addressed via the three-empty-states success criterion. paper.design via Paper MCP consulted via sketch sessions (004-006). UI-SPEC approved.

### Phase 11: AI Day Planner + Validator + Proposal UI

**Goal**: User can request an AI-generated day plan, see a validated proposal as a visual diff, and approve/reject/partially-accept it — with no risk of the AI scheduling on top of a real meeting.
**Depends on**: Phase 10
**Requirements**: AIPLAN-01, AIPLAN-02, AIPLAN-03, AIPLAN-04, AIPLAN-05, AIPLAN-06, AIPLAN-07, AIPLAN-08
**Success Criteria** (what must be TRUE):

  1. User can click "Plan my day" on the Planner page; the AI day-planner reads pending tasks, goals, today's GCal events, Guidelines, and cross-domain context (sleep last night, wellbeing fragmentation yesterday) when generating the plan.
  2. Every AI-generated plan goes through a deterministic Python validator post-pass that asserts (a) no overlap with GCal events, (b) no overlap between proposed blocks, (c) blocks fit day boundaries, (d) all hard Guidelines are honored — invalid plans are re-prompted up to 2x before surfacing failure.
  3. User sees the validated plan as a visual diff (proposed blocks vs current state) on the planner page and can approve, reject, or partially-accept by dragging individual blocks in/out; approval materializes the plan as `time_blocks` immediately.
  4. Each AI-generated block surfaces its reasoning ("Scheduled deep work 9-11am because you slept 8h and your morning is your best focus window per past plans").
  5. Plan-generation failures (validator-fail after 2 retries, LLM error) surface to the user with a clear actionable error rather than silently failing, and every plan-generation event is logged to `ai_audit_logs`.

**Plans**: 4 plans
Plans:
**Wave 1**

- [x] 11-01-PLAN.md — Backend AI: ProposedDayPlan schemas + deterministic validator + DayPlanner class with LLM context assembly + retry loop + audit logging (AIPLAN-01, AIPLAN-02, AIPLAN-03, AIPLAN-08) — completed 2026-05-26

**Wave 2** *(blocked on Wave 1 completion)*

- [x] 11-02-PLAN.md — Router + frontend wiring: POST /ai-plan and /ai-plan/feedback endpoints + frontend API functions + useAiPlan hook + proposalStore with localStorage persistence (AIPLAN-05, AIPLAN-07) — completed 2026-05-26

**Wave 3** *(blocked on Wave 2 completion)*

- [x] 11-03-PLAN.md — Proposal grid UI: ProposedBlock (striped overlay + AI badge), AcceptRejectControls, BulkApproveBar, PlanMyDayButton, PlanLoadingOverlay, PlanErrorCard + TimeGrid/Planner.tsx integration (AIPLAN-01, AIPLAN-04, AIPLAN-07) — completed 2026-05-26

**Wave 4** *(blocked on Wave 3 completion)*

- [x] 11-04-PLAN.md — Reasoning rail: StrategyCard, ReasoningTimeline, TimelineItem, SkippedTasksSection, GuidelinesProjection + FeedbackModal + ReasoningRail transformation + bidirectional highlighting (AIPLAN-04, AIPLAN-06) — completed 2026-05-26

**Gap Closure**

- [x] 11-05-PLAN.md — ProposedBlock title resolution: extract resolveBlockTitle shared utility, thread taskMap from Planner→TimeGrid→ProposedBlock (gap closure) — completed 2026-05-26

**UI hint**: yes
**Needs research**: yes (completed — UI-SPEC + PATTERNS.md + sketch-findings-jarvis SKILL)
**Notes**: PITFALLS #3 (AI hallucinating overlapping slots) is the project-killer mitigation — validator post-pass is non-negotiable, encoded as success criterion #2. paper.design consulted via sketch sessions (007-010). UI-SPEC approved.

### Phase 12: Telegram Day-Replan (Triage + Dispatcher)

**Goal**: User can replan their day from Telegram in free-form text — Jarvis disambiguates intent, applies the action, and confirms back.
**Depends on**: Phase 11
**Requirements**: TGREPLAN-01, TGREPLAN-02, TGREPLAN-03, TGREPLAN-04, TGREPLAN-05, TGREPLAN-06
**Success Criteria** (what must be TRUE):

  1. A free-form Telegram message ("move my 3pm to 4", "snooze deep work", "cancel my afternoon walk") is recognized as a planner-action via the extraction triage layer, which lands in the same phase as the slot-action extractor (no fourth-peer extractor without triage).
  2. Triage disambiguates between task-action, planner-action, and new-capture; ambiguous messages surface inline-keyboard disambiguation buttons mirroring existing Telegram patterns.
  3. High-confidence planner-actions auto-apply and reply with a confirmation message; low-confidence planner-actions stage a pending action with inline-keyboard buttons for user confirmation.
  4. Supported planner-action types in v2.0a are `move_slot`, `snooze_slot`, `cancel_slot`, `extend_slot`, `shorten_slot` — and `planner/actions.py` is the only write path (applies the action, logs to `ai_audit_logs`, updates planner state).

**Plans**: 2
**UI hint**: no
**Needs research**: no
**Notes**: PITFALLS #5 (Telegram extractor collision) — triage layer MUST land in this same phase as the slot-action extractor, not as a fourth peer. No new web UI in this phase (Telegram inline-keyboard only).

## Progress

| Phase | Milestone | Plans Complete | Status | Completed |
|-------|-----------|---------------|--------|-----------|
| 1. Ingredient Editor UI | v1.0 | 2/2 | Complete | 2026-05-19 |
| 2. Unit Conversions & Food Library | v1.0 | 2/2 | Complete | 2026-05-19 |
| 3. AI Extraction Integration | v1.0 | 1/1 | Complete | 2026-05-19 |
| 4. Portion Math | v1.0 | 5/5 | Complete | 2026-05-20 |
| 5. Timezone Foundation | v2.0a | 3/3 | Complete   | 2026-05-21 |
| 6. Tasks UI (Board + List) | v2.0a | 3/3 | Complete | 2026-05-23 |
| 7. Guidelines Domain | v2.0a | 3/3 | Complete   | 2026-05-22 |
| 8. Google Calendar OAuth (Read-Only) | v2.0a | 3/3 | Complete   | 2026-05-22 |
| 9. Planner Models + compute_day Boundary | v2.0a | 2/2 | Complete | 2026-05-25 |
| 10. Planner Page UI (Manual Mode) | v2.0a | 6/6 | Complete    | 2026-05-26 |
| 11. AI Day Planner + Validator + Proposal UI | v2.0a | 5/5 | Complete | 2026-05-26 |
| 12. Telegram Day-Replan (Triage + Dispatcher) | v2.0a | 0/? | Not started | — |

---
*Roadmap created: 2026-05-19*
*Last updated: 2026-05-26 — Phase 11 plans created (4 plans, 4 waves)*
