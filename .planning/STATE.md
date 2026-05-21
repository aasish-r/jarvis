---
gsd_state_version: 1.0
milestone: v2.0a
milestone_name: Daily Planner — Planning Layer
status: planning
last_updated: "2026-05-21T09:21:57.128Z"
last_activity: 2026-05-21 — v2.0a roadmap created (8 phases, 51 requirements mapped)
progress:
  total_phases: 8
  completed_phases: 0
  total_plans: 0
  completed_plans: 0
  percent: 0
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-05-21)

**Core value:** When the user opens Jarvis at the start of the day, they see a planned day informed by their goals, calendar, and Guidelines — and can adjust it inline or via Telegram.
**Current focus:** v2.0a — Daily Planner (Planning Layer). Roadmap defined; Phase 5 (Timezone Foundation) is next.

## Status

Roadmap for v2.0a defined. 51 v1 requirements mapped to 8 phases (5-12). Phase 5 is the foundation gate; nothing else can land until it does.

| Phase | Status | Progress |
|-------|--------|----------|
| 5 — Timezone Foundation | Pending (next) | 0% |
| 6 — Tasks UI (Board + List) | Pending | 0% |
| 7 — Guidelines Domain | Pending | 0% |
| 8 — Google Calendar OAuth (Read-Only) | Pending | 0% |
| 9 — Planner Models + compute_day Boundary | Pending | 0% |
| 10 — Planner Page UI (Manual Mode) | Pending | 0% |
| 11 — AI Day Planner + Validator + Proposal UI | Pending | 0% |
| 12 — Telegram Day-Replan (Triage + Dispatcher) | Pending | 0% |

## Deferred Items (carried into v2.0a)

| Category | Item | Status |
|----------|------|--------|
| verification_gap | Phase 04 JetBrains Mono font token (cosmetic, v1.0) | partial — pre-existing |
| todo | jetbrains-mono-token-fix | pending — cosmetic |
| pre-existing | RailWidget self-fetches via `useEffect` (cache invalidation gap) | acknowledged in v1.5 close |

## Accumulated Context

### Key decisions locked at roadmap time

- Phase 5 (Timezone Foundation) gates every other phase in v2.0a (PITFALLS #2 — project-killer).
- Phase 8 (GCal) MUST surface `reauth_required` UI state explicitly; never silently show an empty calendar (PITFALLS #1).
- Phase 11 (AI Day Planner) MUST run a deterministic Python validator post-pass after every LLM plan generation; re-prompt up to 2x on validation failure (PITFALLS #3).
- Phase 12 (Telegram replan) MUST land the triage layer in the same phase as the slot-action extractor — no fourth-peer extractor (PITFALLS #5).
- Phase 10 (Planner UI) MUST ship three explicit empty states with CTAs (PITFALLS #6).
- `time_blocks` is a NEW table; do NOT overload `Task.scheduled_time` (architecture decision).
- `planner.compute_day(user_id, date) → DayPlan` is the single read-boundary every surface uses (mirrors v1.5 `wellbeing.summary()`).
- Guidelines default to soft (warning); hard mode is opt-in per Guideline (PITFALLS #8).
- All UI phases (6, 7, 8, 10, 11) MUST consult paper.design via Paper MCP before coding.

### Phases needing phase-research (3 of 8)

- Phase 8 (GCal OAuth) — first OAuth integration; refresh-token edge cases; reauth UX design.
- Phase 10 (Planner UI) — new layout pattern; paper.design mockup including three empty states.
- Phase 11 (AI Day Planner) — validator post-pass design; adversarial prompt testing.

The other 5 phases follow established Jarvis patterns and skip phase-research.

## Current Position

Phase: 5 — Timezone Foundation (pending)
Plan: —
Status: Roadmap approved; ready to plan Phase 5
Last activity: 2026-05-21 — v2.0a roadmap created (8 phases, 51 requirements mapped)

## Operator Next Steps

- Run `/gsd:plan-phase 5` to begin planning the Timezone Foundation phase.

---
*Last updated: 2026-05-21 after v2.0a roadmap creation*
