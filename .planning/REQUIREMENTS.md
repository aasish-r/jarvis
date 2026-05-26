# Requirements: Jarvis v2.0a — Daily Planner (Planning Layer)

**Defined:** 2026-05-21
**Core Value:** When the user opens Jarvis at the start of the day, they see a planned day informed by their goals, calendar, and Guidelines — and can adjust it inline or via Telegram.

---

## v1 Requirements (this milestone)

Each requirement maps to exactly one phase via traceability table at bottom.

### Foundation

- [ ] **FOUND-01**: User has a `timezone` field on their account (IANA name, defaults to system at signup) so all date/time calculations honor their local time
- [ ] **FOUND-02**: System provides a canonical `today(user_id)` helper used by all v2.0a code paths so timezone semantics are consistent across planner, GCal, Guidelines, and AI plan generation
- [ ] **FOUND-03**: Wellbeing rollups continue working correctly when user's timezone is non-UTC (regression protection for the v1.5 "UTC is fine" decision)

### Tasks UI

- [ ] **TASKS-01**: User can view all tasks in a board (kanban) view grouped by priority lanes (1-5)
- [ ] **TASKS-02**: User can view all tasks in a list view with sortable columns (priority, due date, scheduled date, status)
- [ ] **TASKS-03**: User can create a new task inline from the Tasks page with title, priority, due date, and goal-link
- [ ] **TASKS-04**: User can edit a task's title, priority, due date, scheduled date, scheduled time, estimated minutes, and goal-link inline
- [ ] **TASKS-05**: User can drag a task between priority lanes in the board view to change its priority
- [ ] **TASKS-06**: User can mark a task complete from either view; completed tasks fade out (don't disappear immediately)
- [ ] **TASKS-07**: User can filter tasks by status (active / completed / all) and by goal
- [ ] **TASKS-08**: All Tasks UI surfaces conform to paper.design tokens (verified against Paper MCP)

### Google Calendar Integration

- [ ] **GCAL-01**: User can connect their Google account from Settings via OAuth2 consent flow with `calendar.readonly` scope
- [ ] **GCAL-02**: User can see a list of their Google calendars and select which ones the planner should honor (multi-calendar picker)
- [ ] **GCAL-03**: User can disconnect their Google account from Settings; subsequent planner views fall back to no-calendar mode
- [ ] **GCAL-04**: System refreshes the OAuth access token automatically using the stored refresh token; refresh failures set the account status to `reauth_required`
- [ ] **GCAL-05**: When account status is `reauth_required`, the planner page shows a banner prompting the user to reconnect, and never silently shows an empty calendar
- [ ] **GCAL-06**: System handles cancelled events correctly — events with `status=cancelled` are excluded from planner constraints
- [ ] **GCAL-07**: System handles all-day events correctly — `date`-only events render as full-day blocks rather than ambiguous time-zoned events
- [ ] **GCAL-08**: GCal Settings UI surfaces (connect, calendar picker, reauth banner) conform to paper.design tokens

### Guidelines

- [ ] **GUIDE-01**: User can declare a time-budget Guideline (kind=time_budget) with a category ("focus", "personal", "exercise"), target minutes, period (daily or weekly), and dow_mask (which days of week it applies to)
- [ ] **GUIDE-02**: User can declare a rule Guideline (kind=rule) with type ("no_meetings_before", "no_meetings_after", "protect_block"), parameters (e.g., time=10am), and dow_mask
- [ ] **GUIDE-03**: User can mark each Guideline as soft (warning when violated) or hard (blocker for AI plan generation); soft is the default
- [ ] **GUIDE-04**: User can edit and delete Guidelines from the Guidelines management page
- [x] **GUIDE-05**: User can see Guidelines surfaced inline on the planner page — current daily progress against time budgets ("focus: 2.3h / 4h target") and rule violations ("3pm meeting violates 'no meetings after 2pm Friday' rule")
- [ ] **GUIDE-06**: Guidelines management UI conforms to paper.design tokens

### Daily Planner — Manual Mode

- [x] **PLAN-01**: User can open a Planner page that shows today's day-view with a time axis (00:00-24:00, configurable view range)
- [x] **PLAN-02**: Planner page renders Google Calendar events as read-only blocks on the time axis when GCal is connected
- [x] **PLAN-03**: User can drag an unscheduled task from a side panel onto a time slot to schedule it (creates a `time_block` linked to the task)
- [x] **PLAN-04**: User can resize a scheduled `time_block` by dragging its bottom edge to change duration
- [x] **PLAN-05**: User can move a scheduled `time_block` by dragging it to a new time slot
- [x] **PLAN-06**: User can delete a scheduled `time_block` (returns the task to the unscheduled side panel; doesn't delete the task)
- [x] **PLAN-07**: User can navigate to past or future days via day-strip navigation
- [x] **PLAN-08**: When the planner page is empty (no GCal connected, no tasks scheduled), it shows three explicit empty states with CTAs: "Connect Google Calendar", "Schedule a task", "Set up Guidelines"
- [ ] **PLAN-09**: All planner reads go through a single `planner.compute_day(user_id, date) → DayPlan` boundary function (mirrors v1.5 wellbeing.summary())
- [x] **PLAN-10**: Planner UI conforms to paper.design tokens (Paper MCP-verified mockups before code)

### AI Day Planner

- [x] **AIPLAN-01**: User can click "Plan my day" on the Planner page to request an AI-generated schedule for today
- [x] **AIPLAN-02**: AI day-planner reads the user's pending tasks (priority, estimated_minutes, due_date), goals, GCal events for today, Guidelines, and cross-domain context (sleep last night, wellbeing fragmentation yesterday) when generating a plan
- [x] **AIPLAN-03**: AI-generated plan goes through a deterministic Python validator that asserts no overlap with GCal events, no overlap between proposed blocks, blocks fit day boundaries (after wake / before sleep), and all hard Guidelines are honored — invalid plans are re-prompted up to 2x before surfacing failure to user
- [x] **AIPLAN-04**: User sees the AI-generated plan as a visual diff on the planner page (proposed blocks vs current state) and can approve, reject, or partially-accept (drag individual blocks in/out)
- [x] **AIPLAN-05**: Approved plan is materialized as `time_blocks` in the database and rendered on the planner immediately
- [x] **AIPLAN-06**: AI plan generation surfaces reasoning per block ("Scheduled deep work 9-11am because you slept 8h and your morning is your best focus window per past plans")
- [x] **AIPLAN-07**: AI plan-generation failures (validator-fail after 2 retries, LLM error, etc.) surface to the user with a clear actionable error rather than silently failing
- [x] **AIPLAN-08**: Plan generation events are logged to `ai_audit_logs` (existing pattern)

### Telegram Day-Replan

- [ ] **TGREPLAN-01**: User can send a free-form Telegram message during the day ("move my 3pm to 4", "snooze deep work", "cancel my afternoon walk") and Jarvis recognizes it as a planner-action via the extraction triage layer
- [ ] **TGREPLAN-02**: Triage layer disambiguates between task-action (defer/complete a task), planner-action (modify a scheduled time block), and new-capture (log a new event/task) — ambiguous messages surface inline-keyboard disambiguation buttons mirroring existing Telegram patterns
- [ ] **TGREPLAN-03**: High-confidence planner-actions auto-apply (mirroring existing free-form action confidence threshold) and reply with a confirmation message
- [ ] **TGREPLAN-04**: Low-confidence planner-actions stage a pending action with inline-keyboard buttons; user taps to confirm or decline
- [ ] **TGREPLAN-05**: Planner-action types supported in v2.0a: `move_slot`, `snooze_slot`, `cancel_slot`, `extend_slot`, `shorten_slot`
- [ ] **TGREPLAN-06**: Planner-action dispatcher (`planner/actions.py`) is the only write path — applies the action, logs to `ai_audit_logs`, and updates the planner state

---

## Future Requirements (deferred to v2.0b — see `seeds/v2-0b-execution-loop.md`)

### Execution & Reflection (v2.0b)

- **EXEC-01**: Browser notification at slot start with Start / Snooze / Cancel actions (each with optional comment)
- **EXEC-02**: End-of-slot auto-prompt with completion check + 1-5 quality rating + optional note
- **EXEC-03**: Cron infrastructure (APScheduler 3.11.x AsyncIOScheduler in-process) with manual-trigger HTTP endpoints
- **EXEC-04**: Auto-generated daily retro on Today + Journal pages
- **EXEC-05**: Auto-cron 7am morning plan-proposal (slipped from v2.0a — Bell suggestion auto-fires, mirrors to Telegram)

### Recurring Tasks (deferred to v2.1)

- **RECUR-01**: User can mark a task as recurring with RRULE (daily, weekly, custom)
- **RECUR-02**: Recurring task instances expand correctly into the planner

### Calendar Defense (deferred to Phase 5)

- **DEFENSE-01**: Two-way Google Calendar write — Jarvis blocks calendar holds for focus blocks
- **DEFENSE-02**: Real-time auto-replan when calendar conflicts emerge

---

## Out of Scope (this milestone)

| Feature | Reason |
|---------|--------|
| Two-way Google Calendar write | Calendar Defense — explicitly Phase 5 work; out of scope until v2.0a + v2.0b prove the read-only model |
| Real-time auto-replan | Approval-first design (PROJECT.md key decision) makes auto-replan a v2.1+ consideration at earliest |
| Mobile native app | Web + Telegram is the surface set (PROJECT.md constraint) |
| Multi-user / shared planning | Single-user app; out of scope for entire project |
| Estimated-time prediction from past tasks | Requires v2.0b slot events as input; correctly v2.0b+ work |
| Cross-browser support for v2.0b notifications | Defer to v2.0b implementation phase |
| Recurring tasks | Deferred to v2.1 — non-trivial schema (instances vs template); v2.0a Guidelines can express weekly intent |
| Auto-cron plan-proposal at 7am | Deferred to v2.0b where APScheduler infra already lands |
| Hard caps on Guidelines as default | PITFALLS research: Reclaim/Sunsama show hard caps cause user override fatigue → defection. Soft is default. |
| Calendar event details beyond title/time/duration | OAuth scope is `calendar.readonly`; we read what we need, no more |

---

## Traceability

All v1 requirements map to exactly one phase. Coverage: 51/51 (100%).

| Requirement | Phase | Status |
|-------------|-------|--------|
| FOUND-01 | Phase 5 — Timezone Foundation | Pending |
| FOUND-02 | Phase 5 — Timezone Foundation | Pending |
| FOUND-03 | Phase 5 — Timezone Foundation | Pending |
| TASKS-01 | Phase 6 — Tasks UI (Board + List) | Pending |
| TASKS-02 | Phase 6 — Tasks UI (Board + List) | Pending |
| TASKS-03 | Phase 6 — Tasks UI (Board + List) | Pending |
| TASKS-04 | Phase 6 — Tasks UI (Board + List) | Pending |
| TASKS-05 | Phase 6 — Tasks UI (Board + List) | Pending |
| TASKS-06 | Phase 6 — Tasks UI (Board + List) | Pending |
| TASKS-07 | Phase 6 — Tasks UI (Board + List) | Pending |
| TASKS-08 | Phase 6 — Tasks UI (Board + List) | Pending |
| GUIDE-01 | Phase 7 — Guidelines Domain | Pending |
| GUIDE-02 | Phase 7 — Guidelines Domain | Pending |
| GUIDE-03 | Phase 7 — Guidelines Domain | Pending |
| GUIDE-04 | Phase 7 — Guidelines Domain | Pending |
| GUIDE-05 | Phase 10 — Planner Page UI (Manual Mode) | Complete |
| GUIDE-06 | Phase 7 — Guidelines Domain | Pending |
| GCAL-01 | Phase 8 — Google Calendar OAuth (Read-Only) | Pending |
| GCAL-02 | Phase 8 — Google Calendar OAuth (Read-Only) | Pending |
| GCAL-03 | Phase 8 — Google Calendar OAuth (Read-Only) | Pending |
| GCAL-04 | Phase 8 — Google Calendar OAuth (Read-Only) | Pending |
| GCAL-05 | Phase 8 — Google Calendar OAuth (Read-Only) | Pending |
| GCAL-06 | Phase 8 — Google Calendar OAuth (Read-Only) | Pending |
| GCAL-07 | Phase 8 — Google Calendar OAuth (Read-Only) | Pending |
| GCAL-08 | Phase 8 — Google Calendar OAuth (Read-Only) | Pending |
| PLAN-01 | Phase 10 — Planner Page UI (Manual Mode) | Complete |
| PLAN-02 | Phase 10 — Planner Page UI (Manual Mode) | Complete |
| PLAN-03 | Phase 10 — Planner Page UI (Manual Mode) | Complete |
| PLAN-04 | Phase 10 — Planner Page UI (Manual Mode) | Complete |
| PLAN-05 | Phase 10 — Planner Page UI (Manual Mode) | Complete |
| PLAN-06 | Phase 10 — Planner Page UI (Manual Mode) | Complete |
| PLAN-07 | Phase 10 — Planner Page UI (Manual Mode) | Complete |
| PLAN-08 | Phase 10 — Planner Page UI (Manual Mode) | Complete |
| PLAN-09 | Phase 9 — Planner Models + compute_day Boundary | Pending |
| PLAN-10 | Phase 10 — Planner Page UI (Manual Mode) | Complete |
| AIPLAN-01 | Phase 11 — AI Day Planner + Validator + Proposal UI | Complete |
| AIPLAN-02 | Phase 11 — AI Day Planner + Validator + Proposal UI | Complete |
| AIPLAN-03 | Phase 11 — AI Day Planner + Validator + Proposal UI | Complete |
| AIPLAN-04 | Phase 11 — AI Day Planner + Validator + Proposal UI | Complete |
| AIPLAN-05 | Phase 11 — AI Day Planner + Validator + Proposal UI | Complete |
| AIPLAN-06 | Phase 11 — AI Day Planner + Validator + Proposal UI | Complete |
| AIPLAN-07 | Phase 11 — AI Day Planner + Validator + Proposal UI | Complete |
| AIPLAN-08 | Phase 11 — AI Day Planner + Validator + Proposal UI | Complete |
| TGREPLAN-01 | Phase 12 — Telegram Day-Replan (Triage + Dispatcher) | Pending |
| TGREPLAN-02 | Phase 12 — Telegram Day-Replan (Triage + Dispatcher) | Pending |
| TGREPLAN-03 | Phase 12 — Telegram Day-Replan (Triage + Dispatcher) | Pending |
| TGREPLAN-04 | Phase 12 — Telegram Day-Replan (Triage + Dispatcher) | Pending |
| TGREPLAN-05 | Phase 12 — Telegram Day-Replan (Triage + Dispatcher) | Pending |
| TGREPLAN-06 | Phase 12 — Telegram Day-Replan (Triage + Dispatcher) | Pending |

**Coverage:**
- v1 requirements: 51 total
- Mapped to phases: 51
- Unmapped: 0

**Phase distribution:**
- Phase 5 (Timezone Foundation): 3 requirements
- Phase 6 (Tasks UI): 8 requirements
- Phase 7 (Guidelines Domain): 5 requirements (GUIDE-01..04, GUIDE-06)
- Phase 8 (GCal OAuth): 8 requirements
- Phase 9 (Planner Models): 1 requirement (PLAN-09)
- Phase 10 (Planner Page UI): 10 requirements (PLAN-01..08, PLAN-10, GUIDE-05)
- Phase 11 (AI Day Planner): 8 requirements
- Phase 12 (Telegram Replan): 6 requirements

**Note on GUIDE-05:** Mapped to Phase 10 (not Phase 7) because it is a planner-page surface — the inline progress + violation rendering depends on the planner page existing. Phase 7 owns the Guidelines management page; Phase 10 owns the planner-page rendering of Guidelines.

---

## Quality Notes

- **Atomic:** Each requirement is one capability. "User can X" form throughout (or "System does Y" for foundation/infra).
- **Independent:** Requirements within a category have minimal mutual dependencies. Cross-category dependencies are managed via phase ordering (FOUND → all; TASKS+GCAL+GUIDE → PLAN; PLAN → AIPLAN; AIPLAN → TGREPLAN).
- **paper.design constraint:** Surfaced as explicit requirements (TASKS-08, GCAL-08, GUIDE-06, PLAN-10) rather than blanket — gives plan-checker a tickable item.
- **Validator post-pass non-negotiable:** AIPLAN-03 is the project-killer mitigation from PITFALLS.md #3 — written as a requirement, not a footnote.
- **Empty-state UX:** PLAN-08 makes the three-empty-states-with-CTAs from PITFALLS #6 a hard requirement, not a polish item.

---
*Requirements defined: 2026-05-21*
*Last updated: 2026-05-21 — traceability table populated by roadmapper (51/51 mapped to phases 5-12)*
