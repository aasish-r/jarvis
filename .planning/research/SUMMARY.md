# Research Summary: Jarvis v2.0a — Daily Planner (Planning Layer)

**Synthesized:** 2026-05-21
**Inputs:** STACK.md, FEATURES.md, ARCHITECTURE.md, PITFALLS.md (4 parallel research outputs)
**Project context:** PROJECT.md, notes/next-milestone-daily-planner.md
**Overall confidence:** HIGH (all four dimensions converged on the same approach)

---

## Executive Summary

Jarvis v2.0a adds a planning layer to an established AI life-coach app: a daily planner that schedules tasks to time slots, read-only Google Calendar integration as constraints, user-declared Guidelines (time budgets + rules), and Telegram conversational replan. **This is Jarvis's first OAuth integration, first time AI prescribes a schedule (not just extracts records), and first major empty-canvas UI surface.**

**Recommended approach:** Leverage existing Jarvis patterns — AI extraction grounding, Bell suggestions, single-boundary domain contracts (mirroring v1.5 `wellbeing.summary()`), late-binding cross-domain reads. The planner extends these to produce **plan proposals as Bell suggestions** that honor Guidelines and pull cross-domain context (sleep/wellbeing/fitness signals) into scheduling reasoning. Use official Google libraries (`google-api-python-client`, `google-auth-oauthlib`) for OAuth, FullCalendar 6.1 for the day-view UI, and a **deterministic validator post-pass** after every LLM plan generation to catch hallucinated time-slot overlaps.

**Two new domains** (`planner/`, `guidelines/`) plus one **`integrations/gcal/`** module slot into the existing architecture cleanly. Zero framework additions — extends current Python 3.12 + FastAPI + SQLAlchemy + React 19 stack.

---

## Top Cross-Cutting Decisions (surfaced by multiple research dimensions)

These decisions emerged from intersection of multiple research files — no single dimension captured them alone. They are the highest-leverage scope decisions for this milestone.

### 1. Timezone infrastructure is a Phase 1 gating requirement

| Source | Evidence |
|--------|----------|
| PITFALLS #2 | "Project-killer. No `users.timezone` today (wellbeing v1 used UTC). Add column + canonical `today()` helper before ANY planner code." |
| STACK | Use `zoneinfo` (stdlib); never `pytz`. |
| ARCHITECTURE | Phase A0 timezone foundation gates Phases A1-A3 + B/C/D. |
| FEATURES | "Plan around my meetings" requires user-local time. |

**Decision:** Phase 1 of v2.0a adds `users.timezone` migration + `today(user_id)` helper. No planner code lands until this is in.

### 2. Deterministic validator post-pass after LLM plan generation is non-negotiable

| Source | Evidence |
|--------|----------|
| PITFALLS #3 | "LLMs treat constraints as suggestions. Project-killer if a plan schedules deep work on top of a meeting." |
| STACK | "LLM proposes, Python disposes" — official-library OAuth + structured output for plan generation. |
| ARCHITECTURE | Anti-pattern #3: never trust LLM output directly for structured persistence. |
| FEATURES | "Reasoning surfaced for every schedule decision" requires structured plan output, not freeform prose. |

**Decision:** AI day-planner phase MUST include validator post-pass that asserts:
- No overlap with Google Calendar events
- No overlap between proposed blocks
- Fits day boundaries (after wake / before sleep)
- Honors hard Guidelines

Re-prompt up to 2x on validation failure. Render plan diff-style for user confirmation.

### 3. Add a new `time_blocks` table — do NOT overload `Task.scheduled_time`

| Source | Evidence |
|--------|----------|
| ARCHITECTURE | Critical architectural decision. Multi-session tasks, GCal mirrored events, and Phase 3.5 slot events all attach naturally to blocks, not tasks. |
| STACK | "Single biggest decision flag for roadmap." |
| FEATURES | Recurring tasks + multi-session splits require separate table. |
| PITFALLS | Schema migration backwards-compat for existing un-scheduled tasks is simpler if blocks are separate. |

**Decision:** New `time_blocks` table in `domains/planner/` owns the slot data. `tasks.scheduled_date` + `tasks.scheduled_time` (already exist) remain for "I want to do this on Tuesday" hint; `time_blocks` are the materialized schedule.

### 4. Empty planner page cold-start needs three explicit empty states

| Source | Evidence |
|--------|----------|
| PITFALLS #6 | First-impression killer. Triple cold-start (no GCal / no tasks / no Guidelines). |
| FEATURES | Users expect Today view even when empty. |
| ARCHITECTURE | UX pitfalls table. |

**Decision:** Phase B3 (Planner UI) deliverable includes Paper.design mockups for THREE empty states + CTAs:
1. No GCal connected → "Connect Google Calendar" link
2. No scheduled tasks → "Schedule a task" or "Plan my day"
3. No Guidelines → "Set up your Guidelines" or "Skip for now"

### 5. Telegram extractor needs a triage layer BEFORE adding slot-action

| Source | Evidence |
|--------|----------|
| PITFALLS #5 | Costly-rework. Three competing extractors (task-action, free-form, planner-action) without triage = ambiguity hell. |
| ARCHITECTURE | Pattern 4 — extend `inbound_disambiguation.py` with triage. |
| FEATURES | Telegram replan depends on disambiguating "move my 3pm" between task-defer and slot-move. |

**Decision:** Add triage layer FIRST in Phase D. Mirror `extraction.py` triage pattern. Any new extractor (slot-action) must route through triage, not be a fourth peer.

---

## Key Findings by Dimension

### Stack (HIGH confidence)

- **google-api-python-client ≥2.196.0** + **google-auth-oauthlib ≥1.4.0** + **google-auth ≥2.53.0** (already transitive)
- **FullCalendar 6.1.20** (`@fullcalendar/react` + timegrid + interaction plugins) over react-big-calendar
- **`@dnd-kit`** keeps cross-component DnD; FullCalendar interaction plugin owns in-grid moves
- **`zoneinfo`** stdlib for timezone math; never `pytz`
- **Anti-recommendations:** pytz, Celery/RQ/Dramatiq, react-dnd, LangChain, gcsa wrapper, OAuth-as-a-service
- **Deferred to v2.0b:** APScheduler 3.11.x (3.x not 4.x — 4.x requires SQLAlchemy data store + asyncpg)

### Features (HIGH confidence)

**Table stakes (must have):**
- Today view with time axis + drag-to-schedule
- Board view (kanban by priority)
- Read-only calendar overlay
- "Plan my day" entry point
- Inline task edit
- Recurring tasks (BUT see Decision #6 below — recommend defer)

**Differentiators (Jarvis advantages):**
- Conversational replan via Telegram (no competitor has this)
- Goals-aware scheduling (planning *from* goals, not just due dates)
- Guidelines as soft constraints honored at plan-time (not after-fact analytics)
- Cross-domain context (sleep/wellbeing/fitness in plan reasoning)
- Plan proposal as Bell suggestion (approval-first vs. Motion/Reclaim auto-apply)
- Reasoning surfaced for every schedule decision

**Anti-features (defer to v2.1+ / Phase 5):**
- Two-way GCal write (Calendar Defense — Phase 5)
- Real-time auto-replan
- Mobile native app
- Multi-calendar sync
- Estimated-time prediction from past tasks (needs Phase 3.5 slot events)

### Architecture (HIGH confidence)

**New components:**
- `backend/app/domains/planner/` — `time_blocks` table + `compute_day(user_id, date) → DayPlan` boundary
- `backend/app/domains/guidelines/` — time budgets + rules + `evaluate_for_slot()` query
- `backend/app/integrations/gcal/` — OAuth, refresh, read-only events fetch (sibling to `domains/`, not inside it)
- `backend/app/ai/day_planner.py` — LLM-powered slotting with cross-domain reads + validator
- `frontend/src/pages/Planner.tsx` — new top-level page

**Extended components:**
- `domains/tasks/` — UI only (board + list views), no schema change
- `domains/telegram/inbound_disambiguation.py` — replan-action extension
- `domains/telegram/active_slots_context.py` — mirrors `active_tasks_context.py`

**Boundary contract:** `planner.compute_day()` is the single read-boundary all surfaces use (Today tile, Planner page, Telegram replan, weekly summary). Mirrors v1.5 `wellbeing.summary()` pattern.

### Pitfalls (HIGH on GCal/Jarvis-internal, MEDIUM on AI-scheduler)

**Project-killers (must address before milestone close):**
1. Refresh tokens silently dying (7-day in Testing mode, 6-month idle)
2. Timezone bugs (no `users.timezone` today)
3. AI hallucinating overlapping time slots
4. Cancelled GCal events treated as still scheduled
5. Telegram extractor collision (3-way ambiguity)
6. Empty planner page cold-start without explicit empty states
7. Treating Guidelines as hard caps (causes user override fatigue → defection)

**Costly-rework risks (5 logged in PITFALLS.md):**
- Recurring event expansion (let Google expand; don't hand-roll RRULE)
- All-day event tz handling (Google returns `date` not `dateTime`)
- Quota limits (calendar.events.list rate-limited)
- Migration paths for existing un-scheduled tasks
- Wellbeing rollup timezone audit (current UTC choice may break when user is UTC-8)

---

## Open Decisions for User (at requirements/roadmap time)

These decisions weren't unambiguous from research; surface to user during requirements scoping:

### D1. Recurring tasks in v2.0a or defer to v2.1?

| Option | Tradeoff |
|--------|----------|
| Include in v2.0a | Table stakes feature; users expect "gym 3x/week" planning |
| Defer to v2.1 (Recommended) | Adds 1-2 phases; non-trivial schema (instances vs. template); cleaner v2.0a |

### D2. APScheduler in v2.0a or fully deferred to v2.0b?

| Option | Tradeoff |
|--------|----------|
| Pull-forward — one cron job for daily plan-proposal at 7am | Adds infrastructure but earns its keep with one feature |
| Defer entirely (Recommended) | User-CTA "Plan my day" button only in v2.0a; v2.0b adds cron+notifications together |

### D3. Guidelines granularity — daily/weekly/per-DOW?

| Option | Tradeoff |
|--------|----------|
| Daily by default + weekly rollup + `dow_mask` (Recommended) | Most flexibility; matches user mental model |
| Daily-only | Simpler schema; loses "no meetings on Friday afternoon" |

### D4. Single-calendar (primary) or multi-calendar in v2.0a?

| Option | Tradeoff |
|--------|----------|
| Hardcode `primary` (Recommended) | Faster ship; multi-calendar in v2.0b adds picker UI |
| Multi-calendar with picker | First-time users want to choose; OAuth scope already covers it |

### D5. Plan-proposal trigger — auto-cron or user-CTA only?

(Same as D2 — they're linked)

### D6. Split v2.0a into v2.0a + v2.0b earlier?

Already decided in /gsd:explore session — milestone is v2.0a (planning layer) and v2.0b is captured as `seeds/v2-0b-execution-loop.md` (execution layer). Synthesis confirms 13 phases at standard granularity is at the upper bound; splitting is correct.

---

## Phases Needing Phase-Specific Research (3 of 13)

When the roadmapper produces phases, these 3 should be flagged with `needs_research: true`:

| Phase | Why | Effort |
|-------|-----|--------|
| **GCal OAuth (A3)** | First external OAuth in project; refresh-token edge cases; reauth-required UI state design | 1-2 days research |
| **Planner UI (B3)** | New layout pattern; paper.design mockup required including 3 empty states | 1 day in Paper MCP |
| **AI Day Planner (C1)** | Validator post-pass design; adversarial prompt testing | 1 day adversarial dev |

The other 10 phases follow established Jarvis patterns and skip phase-research.

---

## Suggested Phase Structure (input to roadmapper, not authoritative)

Standard granularity — 13 phases at the upper bound. Roadmapper should consider whether to compress some phases (e.g., merge B1+B2, or D1+D2+D3) if granularity feels excessive.

**Group A — Foundations:**
- A0: Timezone foundation (gates everything)
- A1: Tasks UI (board + list views)
- A2: Guidelines domain
- A3: Google Calendar OAuth + read

**Group B — Manual Planner:**
- B1: Planner domain models (`time_blocks` table)
- B2: Planner service + `compute_day()` boundary
- B3: Planner page UI (read-only + manual DnD)
- B4: Wire Guidelines + GCal into planner page

**Group C — AI Planner:**
- C1: AI day_planner service (LLM + validator)
- C2: Plan persistence + materialization
- C3: Plan-as-Bell-suggestion (approve/reject UI)

**Group D — Telegram replan:**
- D1: Active-slots context builder (mirrors active_tasks_context)
- D2: Slot-action extraction + triage layer (triage FIRST)
- D3: Slot-action dispatcher (planner/actions.py)

**Build-order constraints:**
- A0 gates A1-A3 + B/C/D (timezone)
- A2 + A3 should land before B4 (planner needs Guidelines + GCal data)
- B1-B4 must complete before C (AI needs the planner to populate)
- C1-C3 should complete before D (replan needs an existing plan to mutate)
- A1 is parallel-safe (independent UI work)

---

## Confidence Assessment by Dimension

| Dimension | Confidence | Notes |
|-----------|------------|-------|
| Stack | HIGH | All version pins verified PyPI/npm 2026-05-21; Context7 docs confirm Google client APIs |
| Features | HIGH | 7 competitors analyzed; table-stakes vs. differentiators clear; MEDIUM only on paywalled vendor mechanics |
| Architecture | HIGH | Reuses wellbeing v1.5 boundary pattern + extraction late-binding pattern; new ground (GCal OAuth, planner UI) well-documented |
| Pitfalls | HIGH on GCal + Jarvis-internal; MEDIUM on AI-scheduler | GCal pitfalls verified against Google docs; AI-scheduler is general LLM reasoning + Jarvis-specific (would benefit from benchmarking if validator approach is contested) |

---

## Files Synthesized

- `.planning/research/STACK.md` (22k chars)
- `.planning/research/FEATURES.md` (25k chars)
- `.planning/research/ARCHITECTURE.md` (33k chars)
- `.planning/research/PITFALLS.md` (45k chars)

**Total:** ~125k chars of research distilled into this 5k-char synthesis.

Roadmapper should read this SUMMARY.md as primary input and dive into individual research files only for specific decisions.
