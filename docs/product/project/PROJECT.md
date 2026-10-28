# Jarvis — AI Life Coach

> **Point-in-time snapshot (content last updated 2026-09-16; banner added 2026-10-04).** This document predates the retirement of the Telegram rail (see [ADR-0032](../../adr/0032-retire-telegram-rail.md)) and later surface changes. Current requirements and milestone state live on the [GitHub issue tracker](https://github.com/aasish-r/jarvis/issues); treat everything below as historical context.

## What This Is

A personal AI life coach that captures life data across many domains (tasks, fitness, nutrition, sleep, mental wellbeing, journaling, browser attention) from many surfaces (web app, Android app, Chrome extension), grounds an extraction-engine LLM in real context, and reflects it back through dashboards, daily narration, and weekly summaries.

Single-user system. Backend = Python/FastAPI + SQLite. Frontend = React/Vite/TypeScript + Tailwind. AI = LiteLLM. UI design language is locked to paper.design tokens via the Paper MCP.

## Core Value

The user can see *why* their day went the way it did — across food, training, sleep, attention, and mood — and Jarvis can reflect honestly using the actual data, not feel-good aggregates.

## Current State

**Shipped milestones:**
- ✅ v1.0 — Transparent Calorie Computation Editor (2026-05-20) — ingredient-level edit + portion math
- ✅ v1.5 — Digital Wellbeing Sensor (2026-05-21) — Chrome extension + `wellbeing` domain + AI grounding
- ✅ v2.0a — Daily Planner — Planning Layer (2026-05-27) — task scheduling + guidelines + GCal + AI day planner
- ✅ v2.0b — Recurring Slots, Completion & Momentum (2026-09-16) — Google-style recurring series with exceptions, one-tap completion with witness copy, chat-driven planning/focus, day-calendar Pane, forgiving momentum on Progress

**Codebase:** ~65k LOC (41k Python + 24k TypeScript + Chrome extension)
**Stack:** FastAPI, SQLAlchemy async, SQLite, React 19, Vite 8, Tailwind 4, LiteLLM, Chrome MV3
**Surfaces today:** web app (login → today/tasks/fitness/journal/progress/weekly/settings/guidelines/planner), Android app (Conversation + typed Capabilities; replaces the retired Telegram rail), Chrome extension (browser attention)

**Domains in backend:**
- `goals/` — goal tracking
- `tasks/` — priority-based task management
- `fitness/` — workouts, weight, PRs (Android app capture)
- `nutrition/` — meals, water, food library, portion math (Android app capture)
- `sleep/` — sleep/wake, quality
- `mental/` — `mental_fitness_logs` table with mood, energy, flow, session_type — **no dedicated UI yet**
- `events/` — generic JSON event stream
- `wellbeing/` — browser attention via Chrome extension
- `guidelines/` — time budgets + rules (soft/hard), consumer contract: `list_guidelines(db, user_id, status='active')`
- `planner/` — `time_blocks` + junction, `compute_day()` single read-boundary, slot CRUD, slot series + recurrence, completion, momentum, focus sessions, AI day planner + validator
- `audit/` — AI audit logs
- `weekly_summaries/` — composite weekly view

**Frontend pages:** Today, Tasks, Fitness, Mental Health, Journal, Progress, WeeklySummary, Settings, Goals, Guidelines, Planner.

## Next Milestone Goals

**Candidates for next milestone:**

- Execution loop — slot notifications, end-of-slot check-in, cron infra, daily retro
- Guideline/rule design rethink — current model may be too limiting

**Workflow for starting next milestone:** use `superpowers:brainstorming` to explore, then `superpowers:writing-plans` to draft per-phase plans.

## Requirements

### Validated

**v1.0 — Calorie Editor:**
- ✓ EDIT-01..08: Ingredient editor (qty/unit/grams/kcal/macros, add/remove, autocomplete)
- ✓ FOOD-01..04: Personal food library + unit conversions + extrapolation
- ✓ AIEX-01..02: Extraction consults saved conversions before LLM
- ✓ SPEC-1..7: Portion math (prepared/consumed scaling, fail-loud on invalid denominators)

**v1.5 — Wellbeing Sensor:**
- ✓ Chrome MV3 extension: pair, capture, queue, alarmed flush
- ✓ `wellbeing` backend domain: link/exchange/events/config/devices/domains/wipe endpoints
- ✓ Paper.design Settings panel: connect, devices, allowlist, wipe
- ✓ WellbeingToday widget on today + progress pages
- ✓ Weekly-summary "Browser attention this week" section
- ✓ Narration enrichment: `_aggregate_today` pulls today's attention summary
- ✓ Extraction grounding: journal-reflection text gets wellbeing system-prompt block
- ✓ All reads through `wellbeing.summary()` (single-boundary contract preserved)

**v2.0a — Daily Planner (Planning Layer):**
- ✓ FOUND-01..03: Timezone foundation (user tz field, `today()` helper, rollup regression) — v2.0a
- ✓ TASKS-01..08: Tasks UI board + list views with priority, edit, drag, filter, animations — v2.0a
- ✓ GUIDE-01..06: Guidelines domain (time budgets + rules, soft/hard, management page, planner inline) — v2.0a
- ✓ GCAL-01..08: Google Calendar OAuth (connect, picker, disconnect, refresh, reauth, cancelled/all-day) — v2.0a
- ✓ PLAN-01..10: Planner page (time grid, drag-to-schedule, resize, move, delete, nav, empty states, compute_day) — v2.0a
- ✓ AIPLAN-01..08: AI day planner (Plan my day, context assembly, validator post-pass, proposal UI, reasoning, error state, audit) — v2.0a

**v2.0b — Recurring Slots, Completion & Momentum:**
- ✓ RECUR-01..08: `slot_series` + lazy occurrence materialization; daily / weekly-by-weekday / monthly; end by date or count; `↻` cadence chip
- ✓ RECUR-09..11: Google-style edit scopes — This slot / This and following / All slots — with past done/missed occurrences never rewritten
- ✓ DONE-01..05: one-tap completion, gold filled state, witness summary with done/planned counts, milestone line, undo via the trust spine
- ✓ MOM-01..04: Progress "Showing up" (rolling 7-day), per-series effort bars, quiet-week line; no streaks, points, or red absences
- ✓ CHAT-01..06: `planner.show_day` / `complete_slot` / `start_focus` / `finish_focus` capabilities; `planner.dayCalendar` Pane with move/resize and a focus pill
- ✓ CI-01: frontend + CI build on Node 24 (`.nvmrc`, Dockerfile, GitHub Actions majors on node24)

### Active

(Next milestone not yet defined. Use `superpowers:brainstorming` to start requirements definition; capture the result as a new milestone block in [REQUIREMENTS.md](REQUIREMENTS.md).)

### Out of Scope (project-wide)

- Site blocking during focus blocks — would trigger extraction of `wellbeing` into a separate service (deferred to v4-equivalent)
- Cross-browser support (Firefox/Safari/Arc) for the wellbeing extension
- Mobile app — at the time of writing deferred; the Android app has since landed (ADR-0028) and now covers the Telegram domains (ADR-0032)
- Shared/multi-user data — single-user app, every query scoped by `user_id`
- Real-time event push from extension — 15-min batch is the intentional choice
- Text-box correction parsing for nutrition — UI-only corrections (more reliable than NLP)

## Context

- **Surfaces are heterogeneous, data is unified.** Web app, Android app, Chrome extension all feed the same `input_sources` + domain models. AI extraction sits above all domains and runs the same way regardless of surface.
- **AI behavior is grounded, not vibe-based.** Every "reflection"-style output (narration, journal prompts, weekly summary, extraction system-prompt blocks) reads from real domain data. New surfaces should follow this pattern.
- **`paper.design` is the source of truth for UI.** All Jarvis-side surfaces conform to its tokens, type scale, spacing, and component idioms. Use Paper MCP (`mcp__plugin_paper-desktop_paper__*`) to confirm before writing UI code. The Chrome extension popup is an explicit exception (lives in browser chrome).
- **Domain isolation is hard.** Domains can read each other but never write across boundaries. AI layer reads via service functions, never directly joins domain tables.
- **Mental domain gained a surface.** `mental_fitness_logs` has mood/energy/flow/session_type fields and is wired to `input_sources`; a dedicated `/mental-health` page now exists. At the time of writing this was flagged as the most obvious next-milestone gap.

## Constraints

- **Tech stack**: SQLAlchemy async + FastAPI + React/Vite/Tailwind 4 — no new frameworks for milestone work
- **AI calls**: All LLM access goes through `app/ai/llm.py` `LiteLLMClient` (never `litellm` direct)
- **Data scoping**: Every query filters by `user_id`; no admin/multi-tenant queries exist
- **AI-generated records**: Start as `status: pending_review` until user confirms
- **Extraction integration**: Cross-domain reads from the AI layer use late-binding imports (see `app/ai/extraction_pipeline.py` `_gather_context`)
- **Wellbeing reads**: Anything reading wellbeing data goes through `wellbeing.summary()` only — preserves the future-extraction boundary
- **UI design**: paper.design via Paper MCP — confirm tokens before coding new surfaces
- **Capture surfaces**: The Telegram rail was retired end-to-end (ADR-0032). Journal capture routes through the typed extraction pipeline (`ai/extraction_pipeline.py` + `ai/extraction_items.py`); `input_sources` is retained as the Journal's own storage (ADR-0051 addendum). The Android app uses the Conversation + typed Capabilities

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| UI-only corrections (no text-box NLP) | More reliable than parsing NLP corrections | ✓ Good (v1.0) |
| Per-ingredient inline "save for future" | Extends correction flow naturally | ✓ Good (v1.0) |
| SCALED storage + RECIPE-VIEW PATCH bodies | Clean separation of display vs persistence math | ✓ Good (v1.0) |
| Fail-loud (None kcal) on invalid portions | Surfaces error to user instead of silent wrong answer | ✓ Good (v1.0) |
| Wellbeing as new domain in same FastAPI app (not separate service) | Lowest deployment cost; extraction boundary preserved via single `summary()` function | ✓ Good (v1.5) |
| Single `summary()` boundary for all wellbeing reads | Future-extraction refactor stays at "swap in HTTP client" | ✓ Good (v1.5) |
| Chrome-only MV3 for V1 | Firefox/Safari adds work for marginal value at single-user scale | ✓ Good (v1.5) |
| Sync rollup recompute on each ingest | Perf test passes 13.7 ms / 200 ms budget; async deferred until needed | ✓ Good (v1.5) |
| Late-binding imports for cross-domain AI reads | Keeps domain isolation; V1-only users never hit V3 paths | ✓ Good (v1.5) |
| `time_blocks` as new table (not overloading Task.scheduled_time) | Clean slot lifecycle; tasks link via M:N junction | ✓ Good (v2.0a) |
| `compute_day()` single read-boundary (mirrors wellbeing.summary()) | 4 consumers (UI, AI, Telegram, weekly) all read same contract | ✓ Good (v2.0a) |
| Guidelines default soft, hard is opt-in | Hard caps cause override fatigue → defection (PITFALLS #8) | ✓ Good (v2.0a) |
| Deterministic validator post-pass after LLM plan generation | Prevents AI hallucinating overlapping slots (project-killer PITFALLS #3) | ✓ Good (v2.0a) |
| Proposals in localStorage (not backend table) | Simple stateless model; unlimited re-runs without cleanup | ✓ Good (v2.0a) |
| paper.design as single UI design authority | Consistency across 6 UI phases without drift | ✓ Good (v2.0a) |
| Enforced design system (`src/ui` primitives + local ESLint `design-system/no-off-system-utilities`) | Future components/copy stay consistent without manual review; lint rejects off-system palette, raw hex, arbitrary type, off-system radius/shadow | ✓ Good (2026-09-11) |
| `slot_series` table + lazy occurrence materialization (not virtual recurrence) | Per-occurrence status/feedback/notifications stay ordinary `time_blocks` rows; partial unique index makes materialization idempotent | ✓ Good (2026-09-16) |
| Witness-first momentum, no streaks/points/punishment | Research note (`docs/product/research/2026-09-16-gamification-patterns.md`) shows even Duolingo/Loop added freeze/gradient mechanics because rigid chains demotivate; fits the design system's "witness, don't measure" | ✓ Good (2026-09-16) |
| Recurring slots don't link tasks in v1 | A task carries one `scheduled_date` and cannot mirror to every occurrence | ✓ Good (2026-09-16) |
| Pane may mount its own `DndContext` | Supersedes the chat-first "DnD is Workspace-only" rule; the day-calendar Pane needs move/resize beside the Conversation | ✓ Good (2026-09-16) |
| Node 24 (latest LTS) for frontend + CI | Node 20 is EOL-adjacent and actions emitted deprecation warnings; all current action majors run on node24 | ✓ Good (2026-09-16) |

## Seeds for Next Milestone

- **Bidirectional journal-mood loop** — extract mood from journal text; surface attention data inside journal reflection
- **Cross-domain mood-impact analysis** — show how a yoga session / walk / workout shifted mood/energy on the same day
- Remember/re-log previous meals ("had yesterday's salad")
- JetBrains Mono font token fix (cosmetic)

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase ships:**
1. Requirements invalidated? → Move to Out of Scope with reason
2. Requirements validated? → Move to Validated with phase reference
3. New requirements emerged? → Add to Active
4. Decisions to log? → Add to Key Decisions
5. "What This Is" still accurate? → Update if drifted

**After each milestone ships:**
1. Full review of all sections
2. Core Value check — still the right priority?
3. Audit Out of Scope — reasons still valid?
4. Update Context with current state

---
*Last updated: 2026-09-16 after recurring slots + momentum (v2.0b)*
