# Architecture Research — Daily Planner (v2.0a Planning Layer)

**Domain:** Personal life-coach planning layer (planner + tasks UI + guidelines + read-only Google Calendar + Telegram day-replan)
**Researched:** 2026-05-21
**Confidence:** HIGH (re-using established patterns from existing domains; only new ground is GCal OAuth)
**Scope:** Architecture deltas for v2.0a only. Cron, slot notifications, retro, snooze-mining are explicitly v2.0b (deferred).

---

## TL;DR

- **2 new domains, 1 new integration, 1 extended domain, 1 extended AI service, 1 new AI service.**
  - NEW domain `planner/` — owns the day-plan model and `compute_day()` boundary
  - NEW domain `guidelines/` — owns time-budget rules
  - NEW integration `integrations/gcal/` — OAuth tokens + read-only event fetch (sibling to `domains/`)
  - EXTENDED domain `tasks/` — board/list UI bindings, no model change
  - EXTENDED AI service `ai/week_planner.py` (or new sibling `ai/day_planner.py`) — produces day plans honoring guidelines + GCal
  - EXTENDED domain `telegram/` — register `replan` action types in `inbound_disambiguation.py`
- **One critical decision: keep `planner.compute_day()` as the single boundary contract** mirroring `wellbeing.summary()`. Pays off the moment GCal/Guidelines need richer querying. Cost is one function — cheap enough to be worth it.
- **Build order is constrained by data dependencies:** Guidelines & GCal tokens before Planner; Planner before Telegram replan; Tasks UI is parallel to all of the above.

---

## System Overview

Existing layered architecture is unchanged. Two new vertical domains plus one external-API integration module slot in cleanly.

```
┌──────────────────────────────────────────────────────────────────────────┐
│                         FRONTEND (React/Vite)                             │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────────┐              │
│  │  Tasks   │  │ Planner  │  │ Settings │  │ Today /      │              │
│  │  page    │  │ page     │  │ panel    │  │ rail widgets │              │
│  │ (board+  │  │ (day     │  │ (guide-  │  │ (planner     │              │
│  │  list)   │  │  rail)   │  │  lines + │  │  tile)       │              │
│  │          │  │          │  │  GCal)   │  │              │              │
│  └────┬─────┘  └─────┬────┘  └─────┬────┘  └──────┬───────┘              │
│       │  React Query (per-domain hooks); Zustand only for DnD            │
└───────┼──────────────┼──────────────┼──────────────┼─────────────────────┘
        │              │              │              │
        │              │              │              │   HTTPS / JWT
┌───────┼──────────────┼──────────────┼──────────────┼─────────────────────┐
│       ▼              ▼              ▼              ▼                      │
│  /api/tasks    /api/planner   /api/guidelines  /api/widgets/planner-tile  │
│                                /api/integrations/gcal                     │
│                                                                            │
│                       ROUTERS  (thin; call services)                       │
├────────────────────────────────────────────────────────────────────────────┤
│                                                                            │
│   AI LAYER  (app/ai/)                                                      │
│  ┌──────────────────────┐   ┌──────────────────┐   ┌────────────────────┐ │
│  │ day_planner.py       │   │ extraction.py    │   │ active_tasks_      │ │
│  │ (NEW or extended     │   │ + replan         │   │ context.py         │ │
│  │  week_planner)       │   │ extractor        │   │ (existing)         │ │
│  └──────────┬───────────┘   └────────┬─────────┘   └────────────────────┘ │
│             │ late-bound reads via service functions                       │
│             ▼                        ▼                                     │
├────────────────────────────────────────────────────────────────────────────┤
│  DOMAIN SERVICES  (app/domains/)                                           │
│  ┌────────────┐ ┌────────────┐ ┌────────────┐ ┌────────────┐              │
│  │  tasks/    │ │  planner/  │ │ guide-     │ │  goals/    │              │
│  │ (existing, │ │   (NEW)    │ │ lines/     │ │ (existing) │              │
│  │  UI added) │ │            │ │   (NEW)    │ │            │              │
│  └─────┬──────┘ └─────┬──────┘ └─────┬──────┘ └─────┬──────┘              │
│        │              │              │              │                      │
│        ▼              ▼              ▼              ▼                      │
│              SQLAlchemy async + aiosqlite (existing)                       │
├────────────────────────────────────────────────────────────────────────────┤
│  EXTERNAL INTEGRATIONS  (app/integrations/  — NEW sibling folder)          │
│  ┌────────────────────────────────────────────────────────────────────┐   │
│  │  gcal/   — OAuth token storage + read-only events client           │   │
│  │           (NOT a domain: not user data, just a passthrough cache)  │   │
│  └────────────────────────────────────────────────────────────────────┘   │
│                                                                            │
│  TELEGRAM  (app/domains/telegram/)                                         │
│  ┌────────────────────────────────────────────────────────────────────┐   │
│  │  inbound_disambiguation.py  — extend with replan-action types     │   │
│  └────────────────────────────────────────────────────────────────────┘   │
└────────────────────────────────────────────────────────────────────────────┘
```

### Component Responsibilities

| Component | Responsibility | Status | One-line justification |
|-----------|----------------|--------|------------------------|
| `domains/planner/` | Owns `day_plans` + `day_plan_slots` tables; exposes `compute_day(user_id, date) → DayPlan` boundary; CRUD for slot edits | NEW | A day-plan has its own lifecycle (draft → confirmed → executed) and joins task + gcal + guidelines — too cross-cutting to live in `tasks/`. |
| `domains/guidelines/` | Owns user-declared time budgets and rules; CRUD; resolves "is this slot legal?" queries | NEW | Independent lifecycle from tasks/planner; reused by Phase 4 calendar defense. Putting in `settings/` would lose the schema benefit. |
| `integrations/gcal/` | OAuth token store, refresh, read-only events fetch with cache | NEW | External API I/O — not user-domain data, no CRUD verbs, just an authenticated read passthrough. Sibling to `domains/`, not under it. |
| `domains/tasks/` | Existing CRUD + actions dispatcher | EXTENDED (UI only) | Schema already has `priority`, `scheduled_date`, `scheduled_time`, `estimated_minutes`, `effort_category`, `due_date`. No model change needed for v2.0a. |
| `ai/day_planner.py` (or extended `week_planner.py`) | LLM-powered slotting: backlog tasks + already-scheduled + GCal blocks + guidelines → slot arrangement | NEW or EXTEND | `week_planner.py` already takes `calendar_events` — extend or split, see §"Open Decisions". |
| `domains/telegram/inbound_disambiguation.py` | Existing extractor that stages `task_action`; extend with replan-action variant | EXTENDED | Pattern already exists for "snooze 3pm slot" / "move my deep-work block" — just register new action types. |
| `widgets/planner_tile.py` | Read-only "today's plan" tile for companion rail / Today page | NEW (small) | Mirrors `wellbeing_today.py` — single read function returning a JSON dict. |

---

## Recommended Project Structure (deltas only)

```
backend/app/
├── domains/
│   ├── planner/              # NEW
│   │   ├── models.py         # DayPlan, DayPlanSlot
│   │   ├── schemas.py        # DayPlanResponse, SlotCreate, SlotUpdate, ComputeRequest
│   │   ├── service.py        # CRUD + compute_day() boundary
│   │   ├── router.py         # /api/planner endpoints
│   │   └── compute.py        # day-plan composition (calls AI, merges GCal+Guidelines)
│   ├── guidelines/           # NEW
│   │   ├── models.py         # Guideline (kind=budget|rule, ...)
│   │   ├── schemas.py
│   │   ├── service.py        # CRUD + evaluate_for_slot(slot, guidelines)
│   │   └── router.py         # /api/guidelines endpoints
│   └── telegram/             # EXTENDED
│       └── inbound_disambiguation.py   # add replan action types
├── integrations/             # NEW sibling folder (NOT under domains/)
│   ├── __init__.py
│   └── gcal/
│       ├── models.py         # GCalToken (per-user OAuth token)
│       ├── service.py        # OAuth flow + token refresh
│       ├── client.py         # httpx GCal client + cache
│       ├── schemas.py
│       └── router.py         # /api/integrations/gcal endpoints
├── ai/
│   ├── day_planner.py        # NEW (or absorb into week_planner.py — see Open Decisions)
│   └── extractors/
│       └── replan.py         # OPTIONAL: dedicated replan extractor; or extend generic
└── widgets/
    └── planner_tile.py       # NEW: today's plan summary tile

frontend/src/
├── pages/
│   └── Planner.tsx           # NEW: day rail with slots, drag-to-reschedule
├── pages/Tasks.tsx           # EXTENDED: board + list views with priority/scheduling UI
├── api/
│   ├── planner.ts            # NEW
│   ├── guidelines.ts         # NEW
│   └── gcal.ts               # NEW (OAuth start/callback, status)
└── widgets/
    └── PlannerTile.tsx       # NEW
```

### Structure Rationale

- **`integrations/` as sibling to `domains/`:** GCal does not own user data — it's an authenticated read passthrough. Putting it under `domains/` would imply CRUD verbs and domain isolation rules that don't apply. Sibling placement also signals "this is the first external-API integration" so future ones (Slack, Apple Health) follow the same pattern.
- **`planner/compute.py` separate from `service.py`:** Standard CRUD belongs in `service.py`. The composition logic — pull tasks + pull GCal + pull guidelines + call AI + persist slots — is its own entry point; keeping it separate keeps `service.py` testable without LLM/HTTP mocks.
- **`guidelines/` as a full domain (not in `settings/`):** Settings stores key/value config. Guidelines have a richer schema (kind, scope, day_of_week, time_window, soft/hard) and need queries (`list_active_for(date)`). Different lifecycle, different access pattern.
- **No new column on `Task`.** Existing fields cover scheduling. The `DayPlanSlot` table holds the planner-specific bits (slot_start, slot_end, slot_kind=task|gcal|guideline-block, source_task_id, source_gcal_event_id).

---

## Architectural Patterns

### Pattern 1: Single-boundary read contract for cross-cutting domains

**What:** One function on each cross-cutting domain that AI-layer / other domains call. Mirrors the v1.5 wellbeing decision.

**When to use:** When a domain might one day be extracted into its own service, or when its internal schema is likely to evolve.

**Trade-offs:**
- Pro: Future extraction is a one-day refactor (swap function → HTTP client).
- Pro: Consumers don't depend on ORM models, just the dict shape.
- Con: Slight indirection cost. Slight risk that AI-layer reaches around the boundary if no one polices it.

**Example:**
```python
# app/domains/planner/service.py
async def compute_day(db: AsyncSession, user_id: str, target_date: date) -> dict:
    """Single boundary contract. Everything outside `planner/` reads through this."""
    # ... pulls tasks, gcal events, guidelines, runs AI, returns:
    return {
        "date": target_date.isoformat(),
        "slots": [...],          # ordered by start_time
        "guideline_status": {    # adherence summary
            "focus_minutes_used": 180,
            "focus_minutes_target": 240,
            "violations": [],
        },
        "gcal_blocks": [...],    # readonly, just for context
        "unscheduled_tasks": [...],
    }
```

### Pattern 2: External integrations live outside `domains/`

**What:** OAuth-bearing API clients (GCal today, Slack/Apple Health later) live in `integrations/<service>/`, not `domains/`.

**When to use:** Any time we are *consuming* an external API and not *owning* the canonical store.

**Trade-offs:**
- Pro: Clear distinction between "user data we own" and "data we pull on demand."
- Pro: Future "swap to OpenClaw" decision (see decision log 2026-05-05) only touches `integrations/`.
- Con: Yet another folder. Mitigated by it being the only one for v2.0a.

**Example:**
```python
# app/integrations/gcal/service.py
async def list_events_for_day(db, user_id, target_date) -> list[dict]:
    token = await _get_or_refresh_token(db, user_id)
    if not token: return []
    return await _client.list_events(token, target_date)
```

### Pattern 3: Late-bound cross-domain reads from AI layer

**What:** AI services do not import other domains at module-load time. Instead, they late-bind inside the function. Established by `extraction.py:79-86` and `extraction.py:94-109` (wellbeing).

**When to use:** Whenever an AI service needs to read context from a domain that may not exist (older user, feature-flagged off, or future extraction). For v2.0a: day_planner reading guidelines and GCal must follow this.

**Trade-offs:**
- Pro: Avoids circular imports, enables future feature-flags and extractions.
- Con: Slightly slower (per-call import resolution) — negligible at single-user scale.

**Example:**
```python
# app/ai/day_planner.py
class DayPlanner:
    async def plan(self, db, user_id, target_date, backlog_tasks):
        # Late-bind so a deployment without guidelines/gcal yet still works
        guidelines = []
        try:
            from app.domains.guidelines.service import list_active_for_date
            guidelines = await list_active_for_date(db, user_id, target_date)
        except Exception:
            logger.exception("Guidelines unavailable; planning without them")

        gcal_events = []
        try:
            from app.integrations.gcal.service import list_events_for_day
            gcal_events = await list_events_for_day(db, user_id, target_date)
        except Exception:
            logger.exception("GCal unavailable; planning without it")

        # ... LLM call with all available context
```

### Pattern 4: Action-dispatcher extension for Telegram replan

**What:** New replan actions are added to `tasks/actions.py:ACTION_HANDLERS` (or a new `planner/actions.py` if they touch slots not tasks). The free-form Telegram flow already extracts `task_action` against active-task context — adding `slot_action` (snooze/move/cancel) is a parallel registration, not a new pipeline.

**Decision point:** "snooze the 3pm slot" — does it mutate the `Task.scheduled_time` (existing tasks domain), or mutate a `DayPlanSlot` row (new planner domain)? **Answer: mutate the slot, then mirror back to task scheduled_time on confirm.** This keeps tasks-domain writes inside its own service, satisfies the no-cross-write rule, and preserves slot history (snooze count, comments) on the slot row.

**Trade-offs:**
- Pro: Extension cost = one new file (`planner/actions.py`) plus prompt update.
- Pro: Active-task-context pattern (`active_tasks_context.py`) extends naturally to active-slot-context for replan.
- Con: Need a `slot_action` extraction prompt distinct from `task_action`. Doable but careful.

---

## Data Flow

### Flow 1: User opens Planner page (read path)

```
User navigates to /planner?date=2026-05-22
        ↓
Planner.tsx → useDayPlan(date)
        ↓ React Query
GET /api/planner/day?date=2026-05-22
        ↓
planner.router → planner.service.compute_day(db, user, date)
        ↓
        ├─ tasks.service.list_for_date(db, user, date)         [existing]
        ├─ gcal.service.list_events_for_day(db, user, date)    [late-bound, NEW]
        ├─ guidelines.service.list_active_for_date(...)        [late-bound, NEW]
        └─ planner.service.get_or_init_day_plan(db, user, date)
              ├─ if exists: return persisted slots
              └─ if not: returns empty plan (compute on demand by user action)
        ↓
Returns dict with shape from Pattern 1
        ↓
React renders day rail with slots, gcal blocks, guideline progress bar
```

### Flow 2: User clicks "Plan my day" button

```
User clicks Plan-my-day (or planner detects empty + auto-prompts)
        ↓
POST /api/planner/day/compute  body={date, mode: "fresh|merge"}
        ↓
planner.router → planner.compute.compute_and_persist(db, user, date)
        ↓
        ├─ Pull backlog tasks               [tasks.service.list_backlog]
        ├─ Pull GCal events                  [gcal.service.list_events_for_day]
        ├─ Pull guidelines                   [guidelines.service.list_active_for_date]
        └─ ai.day_planner.plan(...)          [LLM via LiteLLMClient]
                ↓
        Persist DayPlan + DayPlanSlot rows
        Mirror schedule_time back to Task rows via tasks.service.schedule_task
                ↓
        Audit log entry (every AI action — existing pattern)
        ↓
Return computed DayPlan
        ↓
Frontend invalidates ["dayPlan", date] and ["weekTasks", week] React Query keys
```

### Flow 3: User drags a task to a slot (slot edit)

```
DnD drop on Planner.tsx
        ↓
PATCH /api/planner/slots/:id  body={start_time, end_time, task_id?}
        ↓
planner.router → planner.service.update_slot(db, user, slot_id, data)
        ↓
        ├─ Validate against guidelines (warn-only, not block — soft constraints)
        ├─ Update DayPlanSlot row
        └─ If slot binds to task: tasks.service.schedule_task(db, task, ...) [own-domain write]
        ↓
Return updated slot + warning list
        ↓
Frontend shows toast if guideline violation warning fired
```

### Flow 4: Telegram day-replan ("snooze the 3pm slot, I'm tired")

```
Telegram inbound message
        ↓
domains/telegram/router → process_message
        ↓
ai.extraction.run(text, ...)        [existing pipeline]
        ↓ triage detects has_task_action OR has_slot_action
        ↓
Active-context loader
        ├─ active_tasks_context.get_active_tasks_context()    [existing]
        └─ active_slots_context.get_today_slots()             [NEW, mirrors above]
        ↓
LLM extracts slot_action {kind: snooze|move|cancel, slot_id, new_time?, reason?}
        ↓
Confidence high → auto-apply via planner.actions.apply_slot_action
        ↓ (mutates DayPlanSlot, mirrors schedule_time back to Task)
        ↓
audit log + outbound confirmation message
```

### Flow 5: Morning suggestion (no scheduler in v2.0a)

v2.0a has **no cron**. Morning prompt is opportunistic:

```
First page load after 6am with date=today
        ↓
Today.tsx fetches widgets/planner-tile
        ↓
planner_tile.fetch checks: has DayPlan for today? if not, surface "Plan my day" CTA
        ↓
User taps CTA → Flow 2
```

(Cron-driven morning push moves to v2.0b along with slot notifications.)

---

## Build Order (constrained by dependencies)

```
Phase A — Foundations (parallelizable)
  ├─ A1. Tasks UI: board + list views with priority + scheduling
  │      (frontend-only; backend already exists. Independent of everything else.)
  ├─ A2. Guidelines domain (backend models + CRUD + Settings UI)
  └─ A3. GCal integration (OAuth, token storage, list_events_for_day)

Phase B — Core planner (depends on A2 + A3 minimally; A1 not required)
  ├─ B1. Planner domain models (DayPlan, DayPlanSlot)
  ├─ B2. compute_day() boundary returning empty/manually-built plan
  ├─ B3. Planner page UI — read view, manual slot creation/edit, DnD
  └─ B4. Wire guidelines + gcal into compute_day output (warnings, blocks)

Phase C — AI day planner (depends on B)
  ├─ C1. ai/day_planner.py (or extend week_planner) — LLM call honoring all context
  ├─ C2. POST /api/planner/day/compute — persist arrangements, mirror to tasks
  └─ C3. "Plan my day" button + CTA tile

Phase D — Telegram replan (depends on B + C)
  ├─ D1. active_slots_context.py
  ├─ D2. slot_action extraction prompt + handler
  └─ D3. planner/actions.py dispatcher with audit logging
```

Phase A items can ship independently and de-risk the planner. **Critical dependency:** B requires A2 (guidelines schema must exist for compute_day signature to be stable) but does NOT require AI (C). Ship the read-only/manual planner first — AI plan generation is additive.

---

## Scaling Considerations

Single-user app (or small family). Scaling is not a real concern, but a few notes:

| Scale | Consideration |
|-------|---------------|
| 1 user | No issue. SQLite + sync recompute fine. |
| 5 users (family) | GCal API quota is per-user OAuth client — fine. AI cost: ~1 call per "Plan my day" tap. |
| 100+ users | Move OAuth client + GCal client to per-user rate-limiting. Still SQLite-OK. |

### Scaling Priorities (when/if)

1. **First bottleneck likely:** LLM cost on day-plan generation. Mitigate: cache last plan, only re-call when backlog or GCal changed materially. Defer until observed.
2. **Second:** GCal API quota with multi-user. Mitigate: 5-minute event cache per user.

Neither is a v2.0a concern.

---

## Anti-Patterns

### Anti-Pattern 1: Putting GCal under `domains/`

**What people do:** Create `domains/calendar/` for Google Calendar integration.
**Why it's wrong:** Implies CRUD ownership, domain-isolation rules. We don't own GCal data; we read it. Conflates external integration with internal domain.
**Do this instead:** `integrations/gcal/`. First citizen of a new top-level concept that future external APIs (Slack, Apple Health, Whoop) join.

### Anti-Pattern 2: Putting day-plan logic in `tasks/`

**What people do:** Add `tasks/planner.py` and have the tasks router compute day plans.
**Why it's wrong:** Day plans are joins across tasks + gcal + guidelines + AI. Tasks domain becomes a god-object. Cross-domain writes (planner mutates guidelines? planner reads gcal?) violate isolation.
**Do this instead:** New `planner/` domain that *reads* tasks/gcal/guidelines and only writes to its own `day_plans` and `day_plan_slots` tables. When a slot binds to a task, it calls `tasks.service.schedule_task(...)` — the task write stays in the task domain.

### Anti-Pattern 3: Letting the AI day_planner directly read ORM models from other domains

**What people do:** `from app.domains.tasks.models import Task; result = await db.execute(select(Task)...)` inside `ai/day_planner.py`.
**Why it's wrong:** AI layer becomes coupled to ORM schemas. Future task-schema migrations break AI. Bypasses service-layer logic (e.g., `_with_comment_counts`).
**Do this instead:** AI layer always calls service functions: `await tasks.service.list_backlog(db, user_id)`. Already enforced by existing patterns (`week_planner.py` takes `backlog_tasks: list[dict]` already serialized by the caller).

### Anti-Pattern 4: Hard-blocking on guideline violations

**What people do:** Refuse to schedule a slot that violates a guideline.
**Why it's wrong:** User's product brain treats guidelines as targets, not laws. Hard-blocking breaks the "GPS reroute, don't refuse" philosophy from the project's design grilling table.
**Do this instead:** Guidelines emit warnings. UI surfaces them. User confirms anyway. Phase 5 "Calendar Defense" later can offer auto-defense, but v2.0a is informational.

### Anti-Pattern 5: Storing GCal event copies long-term

**What people do:** Mirror every GCal event into a local `gcal_events` table.
**Why it's wrong:** External system is source of truth; we get stale data and sync hell.
**Do this instead:** Short-lived in-memory or Redis cache (5-15 min TTL). For v2.0a single-user, just refetch — the read is fast and quota is generous.

---

## Integration Points

### External Services

| Service | Integration Pattern | Notes |
|---------|---------------------|-------|
| Google Calendar API | OAuth 2.0 web flow → store refresh token in `integrations/gcal/models.py:GCalToken` (per-user); read-only `events.list` per day | First external OAuth in this project. Use `google-auth` + `google-api-python-client` or thin httpx wrapper. **Decision needed:** thin httpx vs official client library — see Open Decisions. |
| LiteLLM (existing) | All AI calls via `app/ai/llm.py` | No change. `day_planner.py` follows `week_planner.py` shape exactly. |
| Telegram Bot API (existing) | Inbound webhook + outbound bell mirroring | No change to wiring. New action types = new prompt cases + handler registrations. |

### Internal Boundaries

| Boundary | Communication | Notes |
|----------|---------------|-------|
| `planner` ↔ `tasks` | Planner reads list_backlog, calls schedule_task on slot bind | Tasks-domain write rule preserved. |
| `planner` ↔ `guidelines` | Planner calls `list_active_for_date()`, evaluates per slot | Read-only consumption. |
| `planner` ↔ `integrations/gcal` | Planner calls `list_events_for_day()` | Read-only consumption. Failures degrade gracefully. |
| `ai/day_planner` ↔ `planner` | AI returns arrangements; planner persists | Same shape as `week_planner.py:WeekPlanResult`. |
| `telegram` ↔ `planner` | Telegram replan extractor calls `planner.actions.apply_slot_action` | New module mirroring `tasks/actions.py`. |
| `widgets/planner_tile` ↔ `planner` | Widget calls `planner.service.compute_day` | Same single-boundary contract everyone else uses. |

---

## Open Decisions (require Phase-B/C planning)

1. **`compute_day()` boundary contract — adopt or skip?**
   - **Recommendation: ADOPT.** v1.5 wellbeing's `summary()` decision proved its value (extraction, AI grounding, weekly summary, today widget all consume it). Day plans will be consumed by ≥4 surfaces (Planner page, Today tile, Telegram replan, weekly summary, eventually retro). Symmetry is worth one function.
   - **Cost of skipping:** ~zero today. **Cost of skipping if extracted later:** every consumer rewrites.

2. **Extend `ai/week_planner.py` or create `ai/day_planner.py`?**
   - **Recommendation: NEW `day_planner.py`.** The week-planner already accepts `calendar_events`, but its prompt is week-grain ("spread across days"). Day-grain prompt is different ("fit slots within working hours, honor 4h focus budget, respect 3pm meeting"). Sharing a class would need conditionals at every step. New file, similar shape.
   - **Reuse:** Both call same `LiteLLMClient.complete(...)`; both return dicts; the `_format_insights` helper is shareable.

3. **GCal client: thin httpx wrapper vs official `google-api-python-client`?**
   - **Recommendation: thin httpx wrapper.** The official client pulls a heavy dep tree (grpcio, etc.) for what is two endpoints (token refresh, events.list). A 100-line httpx wrapper is auditable and matches the project's "no new frameworks" constraint. Confidence: MEDIUM (revisit if OAuth refresh proves painful — official client handles edge cases).

4. **Guidelines schema — single table with `kind` discriminator or one-table-per-kind?**
   - **Recommendation: single `Guideline` table** with `kind` ∈ {budget, rule}, `scope` ∈ {daily, weekly}, `dow_mask` for day-of-week, `time_window_start/end` nullable, `target_minutes` nullable. Mirrors how `events` domain uses generic JSON for flexibility.
   - Two-table version is cleaner schema-wise but more migrations on every new guideline kind.

5. **Slot action extractor — dedicated or in generic?**
   - **Recommendation: extend generic extractor with `slot_action` schema.** The triage step already classifies; adding a `has_slot_action` field is one prompt change. A dedicated extractor would mirror `meal.py` but the extraction is structurally identical to `task_action` — overkill for v2.0a.

---

## UI / paper.design Constraint

All new UI surfaces — Planner page, Tasks board+list, Guidelines settings panel, GCal connect flow — must conform to paper.design tokens via the Paper MCP (`mcp__plugin_paper-desktop_paper__*`). Confirm tokens before implementation. Existing pages (Today, Settings) are precedent.

The Planner page in particular is a new layout pattern (vertical day rail with slot cards) — design pass on paper.design before coding is non-negotiable per project policy.

---

## Sources

- `/Users/arampalli/code/misc/jarvis/.planning/PROJECT.md` — architectural constraints, key decisions, single-boundary precedent
- `/Users/arampalli/code/misc/jarvis/docs/TRACKING.md` — Phase 3 + 3.5 + 4 component definitions; OpenClaw deferral note (2026-05-05)
- `/Users/arampalli/code/misc/jarvis/.planning/notes/next-milestone-daily-planner.md` — milestone scope, deferrals
- `/Users/arampalli/code/misc/jarvis/backend/app/domains/tasks/models.py` — confirmed Task already has scheduled_date, scheduled_time, estimated_minutes, effort_category, due_date, priority
- `/Users/arampalli/code/misc/jarvis/backend/app/domains/tasks/service.py` — schedule_task, defer_task, list_backlog patterns
- `/Users/arampalli/code/misc/jarvis/backend/app/domains/tasks/actions.py` — generic action dispatcher precedent
- `/Users/arampalli/code/misc/jarvis/backend/app/domains/telegram/inbound_disambiguation.py` — pending-action staging pattern
- `/Users/arampalli/code/misc/jarvis/backend/app/ai/extraction.py:79-109` — late-bound cross-domain read pattern (active_tasks + wellbeing)
- `/Users/arampalli/code/misc/jarvis/backend/app/ai/week_planner.py` — existing AI planner shape (already accepts calendar_events)
- `/Users/arampalli/code/misc/jarvis/backend/app/widgets/router.py` — widget read pattern for planner tile
- `/Users/arampalli/code/misc/jarvis/backend/app/domains/wellbeing/service.py` — single-boundary `summary()` precedent (cited from project memory)

---
*Architecture research for: v2.0a Daily Planner (Planning Layer)*
*Researched: 2026-05-21*
