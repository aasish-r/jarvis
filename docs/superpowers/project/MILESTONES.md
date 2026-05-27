# Milestones

## v2.0a Daily Planner — Planning Layer (Shipped: 2026-05-27)

**Phases completed:** 7 phases (5-11), 25 plans, 49 tasks
**Timeline:** 6 days (2026-05-21 → 2026-05-27)
**Codebase:** ~65k LOC (41k Python + 24k TypeScript)
**Known deferred items at close:** 5 (see STATE.md Deferred Items)

**Key accomplishments:**

1. Timezone foundation — `users.timezone` + canonical `today(db, user_id)` helper used by every date-bucket call site (15 files refactored)
2. Tasks UI — board + list views with priority-sort, inline editing, goal-link, completion animations, paper.design conformance
3. Guidelines domain — time-budget + rule Guidelines (soft/hard) with management page, DowChipPicker, consumer contract for planner
4. Google Calendar OAuth (read-only) — connect/disconnect, multi-calendar picker, reauth banner, cancelled/all-day event handling
5. Planner backend — `time_blocks` + junction table, `compute_day()` single read-boundary, slot CRUD with task-date mirroring
6. Planner UI — three-column layout (task rail / time grid / reasoning rail), drag-to-schedule, resize, day-strip nav, three empty states, setup card
7. AI Day Planner — LLM context assembly + deterministic validator (4 hard constraints), proposal overlay with per-block accept/reject, reasoning rail with strategy card + feedback modal

**Known gaps:**

- Phase 12 (Telegram Day-Replan) — 6 requirements deferred to next milestone (TGREPLAN-01..06)

**Archives:**

- [v2.0a-ROADMAP.md](archive/milestones-v2.0a/v2.0a-ROADMAP.md)
- [v2.0a-REQUIREMENTS.md](archive/milestones-v2.0a/v2.0a-REQUIREMENTS.md)
- Per-phase specs/plans: `../specs/2026-05-{21..27}-phase-{05..12}-*.md` and `../plans/...`

---

## v1.5 — Digital Wellbeing Sensor (Browser Attention Tracker)

**Shipped:** 2026-05-21
**Phases:** V1 + V2 + V3 (tracked outside `.planning/`, in `docs/superpowers/`)
**Commits:** 19 — `git log --grep='\[wellbeing'`

### Delivered

A passive sensor that streams browser engagement events into Jarvis. Chrome extension (MV3) → `wellbeing` backend domain → rollups → surfaces (today widget, weekly summary section) → AI grounding (narration + extraction). All UI follows paper.design tokens; data flow stays behind the single `wellbeing.summary()` boundary so future extraction into a standalone service is a clean refactor.

### Key Accomplishments

1. New `backend/app/domains/wellbeing/` domain with 5 tables (devices, link tokens, events, daily rollups, tracked domains) + Alembic migration
2. Chrome MV3 extension (`extension/`) with IndexedDB queue, alarmed flush, paired-device auth, options page (capture-titles toggle)
3. Settings panel: pair device, list/revoke devices, manage allowlist, wipe-all-data action
4. WellbeingToday widget (today + progress page surfaces) with sparkline + top-3 distractions
5. Weekly summary "Browser attention this week" section (computed live, no schema change)
6. AI integration: narration aggregator pulls today's wellbeing context; extraction engine grounds journal-reflection text with attention data
7. Sync rollup proven sufficient at 13.7 ms / 200 ms budget (perf test: `tests/test_wellbeing_ingest_perf.py`)

### Stats

- Timeline: 2 days (2026-05-20 → 2026-05-21)
- Tests: 639 backend + 195 frontend, all green
- New code: ~3.5k LOC across `backend/app/domains/wellbeing/`, `extension/`, `frontend/src/widgets/`, `frontend/src/components/WellbeingPanel.tsx`

### Authoritative Docs

- Spec: [../specs/2026-05-20-digital-wellbeing-design.md](../specs/2026-05-20-digital-wellbeing-design.md)
- V1 build progress: [../plans/2026-05-20-digital-wellbeing-progress.md](../plans/2026-05-20-digital-wellbeing-progress.md)
- V2/V3 build plan: [../plans/2026-05-21-digital-wellbeing-v2-v3-build.md](../plans/2026-05-21-digital-wellbeing-v2-v3-build.md)
- Browser walkthrough screenshots: `../plans/2026-05-21-wellbeing-v2-v3-*.png`

### Known Deferred Items (carried into next milestone candidacy)

- `RailWidget` self-fetches via `useEffect`/`getWidgetData` (not React Query) → wipe doesn't refresh rail tile until reload (pre-existing limitation, not regression)
- V4 site-blocking during focus blocks — out of scope; would trigger extraction into `wellbeing-svc`
- No Mental page exists yet — `mental_fitness_logs` table has data shape (mood/energy/session_type/flow_state) but no dedicated UI

### Why v1.5 has no per-phase archive

v1.5 was built fast-mode against superpowers specs/plans (see links above) rather than staged through phase folders.

---

## v1.0 — Transparent Calorie Computation Editor

**Shipped:** 2026-05-20
**Phases:** 4 | **Plans:** 10

### Delivered

Full ingredient-level calorie computation editor with portion math. Users can see how each meal's calories were calculated, fix any step in the chain, save corrections to their personal food library, and handle shared/batch meals with prepared/consumed portion tracking.

### Key Accomplishments

1. Replaced flat MealEditForm with ingredient-expanded editor (qty, unit, grams, kcal, macros per ingredient)
2. Built unit_conversions table + "Save for future" flow that persists both kcal/100g and unit→gram mappings
3. Wired AI extraction to consult user's food library before LLM guessing (with confidence upgrade)
4. Implemented portion math pipeline: prepared_total_g / consumed_g scaling with fail-loud on invalid denominators
5. Editor exposes portion fields behind progressive `✐ split portion` affordance

### Stats

- Timeline: 2 days (2026-05-19 → 2026-05-20)
- Commits: ~52 in milestone scope
- Codebase: ~30,800 LOC (Python + TypeScript)

### Known Deferred Items

- JetBrains Mono font token mismatch (cosmetic, pre-existing) — see `archive/todos/pending/jetbrains-mono-token-fix.md`

### Archives

- [v1.0-ROADMAP.md](archive/milestones-v1.0/v1.0-ROADMAP.md)
- [v1.0-REQUIREMENTS.md](archive/milestones-v1.0/v1.0-REQUIREMENTS.md)
