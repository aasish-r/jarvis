# Phase 11: AI Day Planner + Validator + Proposal UI - Context

**Gathered:** 2026-05-26
**Status:** Ready for planning

<domain>
## Phase Boundary

Ship the AI day-planner: a "Plan my day" button that calls an LLM with rich cross-domain context, validates the generated plan deterministically, and presents a visual proposal overlay on the planner grid for user approval/rejection/partial-accept — with per-block reasoning and optional change-reason capture.

**In scope:**
- New `app/ai/day_planner.py` — LLM prompt builder + orchestrator (context assembly, call, parse)
- New `app/domains/planner/validator.py` — deterministic Python validator post-pass
- New `POST /api/planner/ai-plan` endpoint — triggers plan generation + validation
- Proposal UI overlay on existing Planner page (Phase 10) — proposed blocks with distinct styling
- Per-block accept/reject buttons + bulk "Approve All" action
- Per-block reasoning display in companion rail
- Optional change-reason capture when rejecting/modifying proposed blocks
- Feedback storage in `ai_audit_logs` for future prompt improvement
- Persistent error state UI on validation failure (not ephemeral toast)
- localStorage persistence for pending proposals (survives refresh)

**Out of scope (explicitly):**
- Telegram day-replan (Phase 12)
- Slot lifecycle hooks / start-end notifications (v2.0b)
- Weekly hard-enforcement in the validator (v2.0b — see Phase 9 D-22)
- Recurring task slot expansion (v2.1)
- Auto-cron 7am plan-proposal (v2.0b EXEC-05)
- Pattern-based personalization summary (future — raw feedback included for now)

</domain>

<decisions>
## Implementation Decisions

### Proposal UI interaction model
- **D-01:** **Overlay with distinct styling.** Proposed blocks render directly on the same time grid as existing committed blocks, but with dashed border + translucent gold fill to visually distinguish 'proposed' from 'committed'. Existing blocks stay solid. No side-by-side or takeover views.
- **D-02:** **Per-block accept/reject as primary + bulk "Approve All".** Each proposed block has small accept (checkmark) and reject (X) buttons. Individual control is the primary interaction. Additionally, an "Approve All" button exists (top of proposal area or companion rail) for when the whole plan looks good. Approved blocks materialize as `time_blocks` with `source='ai'`; rejected blocks disappear.
- **D-03:** **Per-block reasoning in companion rail.** All block reasoning is listed in the right companion rail (like a legend). Tapping/hovering a proposed block on the grid highlights its reasoning entry in the rail. Keeps grid visually clean, reasoning scannable as a list.
- **D-04:** **Immediately editable post-approval.** Once approved, AI blocks become regular `time_blocks` with `source='ai'`. User can drag, resize, delete them exactly like manual blocks. No lock window or special treatment.
- **D-05:** **Optional change-reason on reject/modify.** When user rejects a proposed block or modifies it after approval, offer an optional text field for the reason ("Why did you change this?"). Not mandatory — can be dismissed. Stored in `ai_audit_logs.output_data` alongside the action for future prompt improvement. This builds a feedback corpus over time.

### Validator rules + retry flow
- **D-06:** **Hard constraints only trigger re-prompt.** Validator rejects plans that: (a) overlap GCal events, (b) overlap between proposed blocks that are NOT bundled as parallel tasks in the same slot, (c) exceed day boundaries (before wake / after sleep), (d) violate daily hard Guidelines. Soft guideline violations are surfaced as warnings in the proposal UI but do NOT trigger retry. Parallel tasks sharing a time slot are explicitly allowed (Phase 9 M:N junction supports this).
- **D-07:** **Silent retries, final result only.** User clicks "Plan my day", sees a single loading state, and gets either the validated proposal or the error. Retries (up to 2x on validation failure) happen silently. No attempt counter shown.
- **D-08:** **Persistent error state with specific violations.** On failure after 2 retries, a persistent error card appears on the planner page (not a toast) showing: what went wrong ("3pm block overlaps your standup"), actionable guidance ("You can schedule manually or try again"), and a "Try Again" button. Error state persists until dismissed or a successful generation.
- **D-09:** **LLM judgment on task coverage, no validator check.** The LLM decides what to schedule based on prompt context. If it skips a P1 task, that's its reasoning (time constraints, etc.). No validator hard-fail on missing tasks. However, the LLM's reasoning for each block (and any skipped tasks) MUST be clearly visible in the companion rail reasoning list so the user can see why tasks were placed or skipped.

### LLM prompt context strategy
- **D-10:** **Full grounding, conditionally included.** Feed all available cross-domain context: pending tasks (priority, estimated_minutes, due_date, effort_category, goal linkage), GCal events for today, Guidelines (daily + weekly progress with pace data), last night's sleep data, yesterday's wellbeing fragmentation score, goal progress, and past 7 days of plan feedback. Each section is conditionally included — if data exists, include it; if not, omit that section entirely (no empty placeholders or "no data" filler).
- **D-11:** **Weekly pace: note + suggest catch-up if room exists.** Prompt tells the LLM weekly pace status per budget ("exercise: 1h / 3h target, 3 days remaining"). LLM uses judgment: if today has room and the category can compensate, suggest extra. If overloaded, don't force it. Per-block reasoning surfaces this decision. No hard minimums enforced.
- **D-12:** **Past 7 days of plan feedback included.** Recent feedback (rejected blocks, modification reasons, accepted blocks) from `ai_audit_logs` is included as a compact prompt section. Gives the LLM personalization signal from day one of feedback collection. Format: compact JSON array of recent actions with reasons.

### "Plan my day" trigger + state lifecycle
- **D-13:** **AI can suggest moving existing manual blocks.** When user clicks "Plan my day", existing manually-scheduled blocks are NOT treated as immovable constraints. The AI may suggest keeping them, moving them, or replacing them — each as a proposed change the user can individually accept or reject. GCal events remain truly immovable constraints (read-only from external system).
- **D-14:** **Unlimited re-runs.** User can click "Plan my day" as many times as they want. Each run reads the current committed state (including previously-approved AI blocks) and generates a fresh proposal for the full day. Previous pending proposals are discarded on re-run. Simple stateless model.
- **D-15:** **Proposal persisted in localStorage.** Proposed blocks live in localStorage (keyed by user + date). Survives page refresh within the same browser. On page load, if a pending proposal exists in localStorage, it's rendered on the grid. Discarded on approve-all, reject-all, or new plan generation. No backend table for proposals.
- **D-16:** **"Plan my day" button at top of companion rail.** Primary CTA button at the top of the right companion rail (above unscheduled tasks). Prominent, always visible. Disabled during loading. When a proposal is pending, button text changes to "Replan" or similar.

### Claude's Discretion
- Exact LLM prompt template wording and section ordering — optimize for Claude/GPT-4-class models via LiteLLM
- Temperature setting for plan generation (recommend low: 0.3-0.5 for deterministic scheduling)
- Exact shape of the validator error messages and how violations are categorized
- Whether the validator runs as a pure function or as an async function (depends on whether it needs DB reads for GCal/Guidelines or receives them pre-fetched)
- Styling specifics for proposed blocks (exact gold opacity, dashed border weight) — verify with paper.design tokens
- How the companion rail reasoning list scrolls/highlights when user interacts with grid blocks
- localStorage key naming convention and TTL/cleanup logic
- Whether "Approve All" is a button in the rail or a floating action on the grid
- Exact shape of the feedback audit log entries (`action_type` naming, `output_data` structure)

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Roadmap & requirements (locked)
- `.planning/ROADMAP.md` §"Phase 11: AI Day Planner + Validator + Proposal UI" — goal, success criteria (5 items), depends on Phase 10, needs research
- `.planning/REQUIREMENTS.md` §"AI Day Planner" — AIPLAN-01 through AIPLAN-08 (8 requirements)
- `.planning/STATE.md` §"Key decisions locked at roadmap time" — deterministic Python validator post-pass non-negotiable (PITFALLS #3), paper.design verification

### Phase 9 context (the backend contract this phase consumes + extends)
- `.planning/phases/09-planner-models-compute-day-boundary/09-CONTEXT.md` — THE critical upstream:
  - `DayPlan` shape (D-02): `{date, scheduled_blocks, gcal_events, unscheduled_tasks, guidelines}`
  - `TimeBlockOut` schema (D-03): `{id, starts_at, ends_at, block_type, source, status, effort_category, notes, tasks[]}`
  - `GuidelineProgressOut` (D-18): per-guideline progress with pace data
  - Slot CRUD endpoints (D-28): POST/PATCH/DELETE at `/api/planner/slots`
  - Weekly `is_hard` treated as soft (D-22) — validator does NOT enforce weekly hard
  - `source='ai'` attribution (D-07) — new slots created by plan approval use this
  - M:N junction (D-08) — parallel tasks in one slot are valid
  - Phase 9 recommends Phase 11 **transforms** compute_day output for LLM prompt (different shape needs)

### Phase 10 context (the UI surface this phase extends)
- `.planning/phases/10-planner-page-ui-manual-mode/10-CONTEXT.md` — THE UI baseline:
  - Companion rail as task source (D-04): unscheduled tasks in right rail, same rail will show AI suggestions
  - AI suggestion chips anticipated (gold accent, Phase 10 D-04 note about Phase 11)
  - `@dnd-kit/core` drag infrastructure (D-08): existing `DndContext` in AppShell
  - `useDayPlan(date)` React Query hook pattern
  - 30-minute snap intervals (D-02)
  - 8am–10pm visible range default (D-01)

### Pitfalls research
- `.planning/research/PITFALLS.md` §"Pitfall 3" — AI hallucinating overlapping slots is the project-killer; validator post-pass non-negotiable

### Existing AI patterns (precedent)
- `backend/app/ai/week_planner.py` — existing LLM-based scheduling (week planner). Analog for day planner prompt structure
- `backend/app/ai/llm.py` — `LiteLLMClient.complete(prompt, response_model=T)` for structured output
- `backend/app/ai/audit.py` — `log_llm_call(db, user_id, action_type, input_summary, output_data, model_used)` for audit logging

### Design system
- Paper.design tokens (via Paper MCP) — MUST be consulted for proposal overlay styling (dashed border, gold translucent fill, accept/reject button styling)
- Sketch findings skill (`sketch-findings-jarvis`) — validated CSS tokens, card patterns, warm-cream palette

### Conventions
- `CLAUDE.md` (root) — all LLM calls through `app/ai/llm.py`, AI actions logged to `ai_audit_logs`, domain isolation rules
- `backend/CLAUDE.md` — async everywhere, services fat / routers thin, Pydantic schemas for request/response

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`LiteLLMClient.complete(prompt, response_model=T)`** — structured JSON output via Pydantic validation. Day planner will define a `ProposedPlan` Pydantic model as the `response_model`.
- **`WeekPlanner` class** (`app/ai/week_planner.py`) — closest analog. Takes backlog tasks + calendar events + insights, returns JSON scheduling proposals. Day planner follows similar architecture but with stricter validation.
- **`log_llm_call()`** (`app/ai/audit.py`) — audit logging for every LLM call. Day planner will log both the generation event AND per-block user feedback (accept/reject/modify with reasons).
- **`compute_day(db, user_id, date)`** (`app/domains/planner/compute_day.py`) — single read-boundary. Day planner reads this as its primary input context, then transforms for the LLM prompt.
- **Slot CRUD service** (`app/domains/planner/service.py`) — `create_slot`, `update_slot`, `cancel_slot`. Plan approval calls `create_slot` for each accepted block with `source='ai'`.
- **`DraggableTaskChip`** (`frontend/src/components/DraggableTaskChip.tsx`) — already supports `suggestedTime`/`reasoning` props. AI-proposed tasks in the rail can use gold-accent variant.
- **`useDayPlan` hook** — existing React Query pattern for planner data fetching. Invalidate on plan approval.

### Established Patterns
- **Single read-boundary** — `compute_day` is the only way to read the day's plan. AI planner reads it, transforms it for the prompt, then writes approved blocks back via slot CRUD.
- **`source` attribution** — `time_blocks.source` IN `{manual, ai, telegram}`. Plan-approved blocks get `source='ai'`.
- **Pydantic `response_model` for LLM output** — `LiteLLMClient.complete()` already handles JSON parsing + validation. Day planner defines `ProposedDayPlan` schema with blocks + reasoning.
- **Audit logging** — every AI action logs to `ai_audit_logs`. Day planner logs: generation event, validation result, user approval/rejection per block.

### Integration Points
- **New `POST /api/planner/ai-plan`** → triggers generation. Reads `compute_day` output + cross-domain context, calls LLM, runs validator, returns proposed plan (or error with violations).
- **`POST /api/planner/slots`** (existing) → called per approved block on user acceptance. Batch-creates slots with `source='ai'`.
- **`POST /api/planner/ai-plan/feedback`** (new) → stores user's accept/reject/modify actions + optional reasons. Writes to `ai_audit_logs` with structured `output_data`.
- **Frontend: `Planner.tsx`** — extend with proposal overlay state, accept/reject buttons per block, loading state for AI generation, persistent error card.
- **Frontend: `CompanionRail` planner section** — extend with "Plan my day" button (top), reasoning list (below tasks when proposal active).
- **localStorage** — `jarvis_plan_proposal_{userId}_{date}` key for pending proposal persistence.

</code_context>

<specifics>
## Specific Ideas

- **"Per-block accept/reject plus Approve All somewhere"** — hybrid interaction model. Individual control is primary; bulk action for convenience when the plan is good.
- **"Reasoning in the companion rail"** — keeps the time grid visually clean while making AI reasoning scannable. Highlighting between grid block and rail entry creates the connection.
- **"Tasks can be run in parallel"** — validator must NOT flag overlapping proposed blocks when they're bundled as parallel tasks in the same slot. The M:N junction from Phase 9 already supports this.
- **"Show violations somewhere not ephemeral"** — error state is a persistent card on the planner page with specific violation details. Not a toast. Stays until dismissed or resolved.
- **"LLM judgment clearly visible + accept reasons for change"** — transparency is key. Every LLM decision (including skipped tasks) has visible reasoning. User modifications capture optional feedback for future improvement.
- **"AI can suggest moving existing manual blocks"** — the planner has full authority to rethink the day holistically, including suggesting changes to user's manual scheduling. Each suggestion is individually approvable.

</specifics>

<deferred>
## Deferred Ideas

**Within v2.0a (Phase 12 to handle):**
- Telegram replan actions that reference AI-planned blocks ("snooze my 3pm deep work")
- Triage layer disambiguating between task-action and planner-action

**Deferred to v2.0b:**
- Auto-cron 7am plan-proposal (EXEC-05) — requires APScheduler infra
- Slot notifications when AI-planned slots start/end
- Pattern-based personalization summary (aggregate weekly feedback into stable preferences vs raw 7-day feed)
- Weekly hard-enforcement in validator
- "Reclaimed time" display when AI-planned slots finish early

**Deferred indefinitely:**
- Multi-model A/B testing for plan quality comparison
- User-adjustable "planning aggressiveness" slider (how packed the day should be)

</deferred>

---

*Phase: 11-AI Day Planner + Validator + Proposal UI*
*Context gathered: 2026-05-26*
