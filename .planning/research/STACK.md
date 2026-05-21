# Stack Research — v2.0a Daily Planner

**Domain:** Personal life-coach SPA — adding read-only Google Calendar sync, time-block scheduling, and a calendar-style day-view to an existing FastAPI + React 19 + SQLite + LiteLLM monolith.
**Researched:** 2026-05-21
**Confidence:** HIGH (all new libraries verified against PyPI/npm registries on 2026-05-21 and Context7 docs; no version guesses)

> **Scope note.** This document covers ONLY the **net-new** capabilities required by v2.0a:
>   1. Read-only Google Calendar sync (first OAuth-style external integration in this project)
>   2. Time-block / slot primitives extending the existing `tasks` domain
>   3. A calendar-style day-view UI (no such component exists today)
>
> **Existing validated stack — do NOT re-add:** Python 3.12, FastAPI ≥0.115, SQLAlchemy 2.0 async, aiosqlite, Alembic, LiteLLM, pytest + pytest-asyncio, React 19.2, Vite 8, TypeScript 6.0, Tailwind 4, @tanstack/react-query 5.100, react-router-dom 7, axios 1.15, @dnd-kit/core 6.3, react-datepicker 9.1, bcrypt, pyjwt, httpx 0.27, google-cloud-storage 2.18 (already pulls in `google-auth` transitively).
>
> v2.0b items (APScheduler, Web Notifications) are scoped at a high level only — they do not ship in v2.0a but the planner core may need a single recurring "morning replan" job. Whether that ships in v2.0a or slips to v2.0b is a roadmap decision; this doc gives the recommendation either way.

---

## Recommended Stack

### Core Technologies (NEW for v2.0a)

| Technology | Version (latest verified 2026-05-21) | Purpose | Why Recommended |
|------------|---------------------------------------|---------|-----------------|
| **google-api-python-client** | `>=2.196.0` | Google Calendar v3 client (`service.events().list(...)`) | Officially maintained by Google. The discovery-based client is the canonical way to call Calendar v3 from Python. Wraps refresh, batching, and pagination. Avoids hand-rolling 5-6 endpoints (`events.list`, `calendarList.list`, token refresh, error mapping). |
| **google-auth-oauthlib** | `>=1.4.0` | OAuth2 user-flow helper (`InstalledAppFlow`, `Flow`) | Provides the redirect-URI server-side flow we need. Pairs cleanly with FastAPI: `Flow.from_client_config(...)` → `flow.authorization_url(...)` → callback exchanges code for `Credentials`. Without it we'd hand-roll PKCE / state / code-exchange against the token endpoint. |
| **google-auth** | `>=2.53.0` (pulled transitively today by `google-cloud-storage`) | `google.oauth2.credentials.Credentials` — refresh-token storage + auto-refresh | We already have it on the path via `google-cloud-storage`; declaring it explicitly pins the API surface we depend on (`Credentials.from_authorized_user_info`, `to_json`, `refresh`). |

**Rationale for picking the official Google libraries over hand-rolled `httpx` + manual OAuth:**

We already use `httpx` for Telegram and could in theory build a 200-line client. We should **not**. Reasons specific to this milestone:

1. **Token refresh is non-trivial.** Google access tokens expire in 1h; refresh-token rotation, clock skew, `invalid_grant` re-consent flow, and offline-access scopes are all corner cases the official lib has solved.
2. **One OAuth integration today, more later.** TRACKING.md Phase 5 names "Calendar Defense" (two-way calendar write). Standardizing on `google-auth` + `google-api-python-client` now means writes are a one-line scope expansion, not a rewrite.
3. **Discovery-based client tolerates API drift.** Google routinely adds optional fields to event resources; the discovery client picks them up without code changes.
4. **Credentials objects serialize to JSON** (`Credentials.to_json()`), making per-user refresh-token storage in our existing SQLite trivial — see Architecture section below.

### Supporting Libraries (NEW)

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| **@fullcalendar/react** | `^6.1.20` | React 19-compatible calendar grid component | The day-strip / time-axis renderer for the planner. Use only the `timeGrid` view in v2.0a. |
| **@fullcalendar/timegrid** | `^6.1.20` | Day / week vertical time-axis plugin | Required peer for the day-view. |
| **@fullcalendar/interaction** | `^6.1.20` | Drag, resize, click-to-create | Lets users drag tasks into time slots and resize blocks. Reuses our existing `@dnd-kit` mental model but FullCalendar handles its own DnD inside the grid — see "What NOT to use" for why we don't try to wire `@dnd-kit` into the grid. |
| **@fullcalendar/daygrid** | `^6.1.20` *(optional, defer)* | Month view | Only add if/when we ship a month view. Not needed for v2.0a. |
| **`zoneinfo`** (Python 3.9+ stdlib) | stdlib | IANA timezone math | Already on the runtime; **do not** add `pytz`. See "What NOT to Use." |

**Why FullCalendar over react-big-calendar:**

| Criterion | FullCalendar 6.1.20 | react-big-calendar 1.19.4 |
|-----------|---------------------|----------------------------|
| React 19 support | ✅ Official peer dep `^16-^19` | ✅ Peer dep `^16-^19`, but ecosystem traction has stalled |
| TypeScript types | ✅ First-class, shipped in core | ⚠️ `@types/react-big-calendar` is community-maintained; lags |
| Drag/resize in time-grid | ✅ Built-in (`interactionPlugin`) | ⚠️ Requires `withDragAndDropHOC` + react-dnd; conflicts with our `@dnd-kit` choice |
| Tailwind styling | ✅ Plain CSS classes; trivial to override with Tailwind utilities or a CSS reset | ⚠️ Heavier opinionated styles; harder to bend to paper.design tokens |
| Bundle size | ~110 KB (core + timegrid + interaction, gzipped ~35 KB) | ~75 KB | 
| Maintenance velocity | Active (6.1.x in 2026, monthly releases) | Active but slower; major API churn between 0.x → 1.x |
| Locale + i18n | First-class, lazy-loadable | First-class via moment/luxon/date-fns localizers |
| **Decision driver** | **Drag-resize works without a second DnD lib + paper.design fits cleanly** | — |

If the user later pushes back on bundle size, react-big-calendar is the fallback — but only if we drop the requirement for in-grid drag-resize.

### Backend Integration Points (using EXISTING libs — no new deps)

| Existing capability | New use in v2.0a | Notes |
|----|----|----|
| `httpx>=0.27.0` | NOT used for Google Calendar | Reserved for Telegram, USDA, future direct-HTTP integrations. Don't bypass `google-api-python-client`. |
| `pydantic>=2.0.0` | New `CalendarEvent` / `TimeBlock` / `PlannerSlot` schemas | Standard domain pattern. |
| `LiteLLMClient` (`app/ai/llm.py`) | Day-replan proposals + Telegram free-form replan extraction | Already wired; new prompts, no new lib. |
| `app/core/inputs/InputSource` | Telegram day-replan messages flow through here | No new ingestion path. |
| `domains/telegram/inbound_disambiguation.py` | Extend `task_action` extractor with `replan_day` / `move_slot` actions | Pattern already exists (`TRACKING.md:88`). No new lib. |
| `aiosqlite` + `sqlalchemy[asyncio]` | New tables: `calendar_accounts`, `calendar_events_cache`, `time_blocks` (or extend `tasks`) | Standard Alembic migration. |
| `domains/audit` | Log every calendar sync + every planner write | Existing pattern. |

### Frontend Integration Points (using EXISTING libs — no new deps)

| Existing capability | New use in v2.0a | Notes |
|----|----|----|
| `@dnd-kit/core` | Drag tasks **from the task list** onto the calendar | FullCalendar's `Draggable` (from `@fullcalendar/interaction`) understands plain DOM drags via the HTML5 DnD API. We wire the source side as `draggable` divs (not `@dnd-kit` sortable items) for the cross-component drop target. Inside the calendar grid itself, FullCalendar's own DnD handles slot moves/resizes. Two DnD systems coexist by component boundary. |
| `@tanstack/react-query` | New query keys: `["calendar", date]`, `["plannerDay", date]`, `["calendarAccounts"]` | 30 s `staleTime` mirrors existing pattern. Calendar refresh button = `queryClient.invalidateQueries(["calendar"])`. |
| `react-datepicker` | Reuse for "schedule task to date" if not absorbed into the day view | Already on path. |
| native `Date` + `frontend/src/lib/dates.ts` | Time-block math (start/end, overlap detection) | Stay native — don't add date-fns or Luxon for v2.0a. See "What NOT to Use." |

### Development Tools

| Tool | Purpose | Notes |
|------|---------|-------|
| `pytest-httpx` (already in `dev` extras) | Mock Google Calendar HTTP responses in tests | We already use it for Telegram tests; same pattern. **Do not** add `vcrpy` — overkill for our test surface. |
| `responses` or **`pytest`-only fixtures with `unittest.mock.patch`** for `googleapiclient.discovery.build` | Unit-test the calendar service without hitting the network | Patch the `service` object; assert calls and feed canned event payloads. Cheaper than full HTTP mocking. |

---

## Installation

```bash
# Backend (add to pyproject.toml [project.dependencies])
google-api-python-client>=2.196.0
google-auth-oauthlib>=1.4.0
google-auth>=2.53.0  # promote from transitive to explicit
```

```bash
# Frontend (add to frontend/package.json dependencies)
npm install \
  @fullcalendar/core@^6.1.20 \
  @fullcalendar/react@^6.1.20 \
  @fullcalendar/timegrid@^6.1.20 \
  @fullcalendar/interaction@^6.1.20
```

---

## Architecture Decisions (specific to v2.0a)

### Google Calendar OAuth: token storage + scopes

**Scope (v2.0a, read-only):**
```
https://www.googleapis.com/auth/calendar.readonly
https://www.googleapis.com/auth/calendar.events.readonly  # narrower; prefer this
```

Use the narrower `calendar.events.readonly` only if we also separately request `calendar.calendarlist.readonly` for picking which calendars to sync. Otherwise `calendar.readonly` covers both. **Recommendation: start with `calendar.readonly`** (one scope, one consent screen) and tighten later. HIGH confidence — verified against Google's published scope list.

**Storage:**

New table `calendar_accounts`:
```
id, user_id, provider='google', email, credentials_json (TEXT — Credentials.to_json()),
   scopes (JSON), connected_at, last_sync_at, last_sync_error
```

`credentials_json` stores the result of `Credentials.to_json()` — an opaque blob containing `refresh_token`, `client_id` reference, `token_uri`, `scopes`, `expiry`. On every fetch:
```python
creds = Credentials.from_authorized_user_info(json.loads(row.credentials_json))
if creds.expired and creds.refresh_token:
    creds.refresh(google.auth.transport.requests.Request())
    row.credentials_json = creds.to_json()  # persist new access token
```

**Scope check before every sync:** pulled from training data, this can break silently when Google revokes a refresh token. Wrap every `service.events().list()` call to catch `RefreshError` → mark `last_sync_error="reauth_required"` → surface in UI. MEDIUM confidence on UX detail; HIGH confidence that `RefreshError` is the right exception class.

### Time-block model: extend `tasks` vs. new table

The existing `Task` model already has `scheduled_date` (Date) and `scheduled_time` (Time, start-only). For v2.0a we need:
- A duration (or end_time)
- The ability to schedule the **same** task across multiple sessions (one task → many time-blocks for spaced sessions)
- The ability to put **non-task** blocks on the calendar (rest, lunch, "from Google Calendar")

**Recommendation:** Add a new `time_blocks` table; do NOT overload `Task`.

```
time_blocks:
  id, user_id, task_id (nullable FK), calendar_event_id (nullable FK),
  block_type ENUM('task','rest','meal','external_calendar','focus','other'),
  starts_at DATETIME, ends_at DATETIME, source ENUM('manual','planner','calendar_sync'),
  status ENUM('planned','in_progress','done','snoozed','cancelled'),
  notes TEXT
```

Why a separate table:
- Tasks stay "what to do"; time-blocks stay "when it happens." Clean separation makes Phase 3.5 slot events trivially attachable (one slot_event row per `time_blocks.id`).
- Multiple blocks per task ("split this 2h task into 2x 1h sessions") falls out for free.
- Google Calendar events can be mirrored as `block_type='external_calendar'` rows without polluting the tasks table.

This is the single biggest architectural decision in this milestone — flag it clearly to the roadmap author.

### Day-view component: build on FullCalendar primitives

Use FullCalendar's `<FullCalendar plugins={[timeGridPlugin, interactionPlugin]} initialView="timeGridDay">` and pass:
- `events` = merged stream of `time_blocks` + `calendar_events_cache` (transformed to FC's event shape)
- `eventDrop` / `eventResize` → mutation hooks that PATCH `time_blocks`
- `selectable` + `select` → "click-and-drag to create a focus block"

Wrap in `frontend/src/components/DayPlanner/` with paper.design-styled CSS overrides (Paper MCP confirms tokens). Do NOT fork FullCalendar's CSS; use specificity overrides in a single `dayPlanner.css` (or scoped Tailwind classes via `eventClassNames` callback).

### v2.0b previews (do not ship in v2.0a)

| Capability | Library | Notes |
|----|----|----|
| In-process scheduler ("morning replan" cron) | **APScheduler 3.11.x** with `AsyncIOScheduler` | Wire into FastAPI lifespan. **Do NOT use APScheduler 4** in v2.0a/v2.0b — it's a major rewrite that requires a SQLAlchemy data store + event broker (the docs assume Postgres/asyncpg). 3.11 fits in-process with a memory job store, which matches our single-pod deployment. HIGH confidence — verified against agronholm/apscheduler docs. |
| Web Notifications | Browser `Notification` API + a Service Worker for background fire | Native API, no library. The known constraint (notification only fires when SW alive) is documented in TRACKING.md and doesn't change library choice. |

If v2.0a ships a single recurring "generate tomorrow's draft plan at 4am" job, add APScheduler 3.11.x; otherwise defer entirely.

---

## Alternatives Considered

| Recommended | Alternative | When to Use Alternative |
|-------------|-------------|-------------------------|
| `google-api-python-client` + `google-auth-oauthlib` | `httpx` + manual OAuth2 | If we ever drop down to a calendar provider Google doesn't offer a Python SDK for (Outlook, CalDAV). For Google itself — never. |
| `google-api-python-client` | `gcsa` (gcsa.google.com — third-party Calendar wrapper) | Smaller API surface, friendlier objects, but it's a thin wrapper over the same SDK and lags official releases. Not worth the indirection. |
| FullCalendar | `react-big-calendar` 1.19.4 | If bundle size becomes a hard constraint AND we drop in-grid drag-resize. Our paper.design styling needs make this less clean than FullCalendar. |
| FullCalendar | Custom-built grid with CSS Grid + `@dnd-kit` | Only if we must control every pixel of UX. Cost: ~2-3 phases of UI work that FullCalendar gives us in 1. |
| Native `Date` + `Intl.DateTimeFormat` | `date-fns 4.2` | Add only if we find ourselves writing `addDays`/`differenceInMinutes` more than 3-4 times. Day-view math is mostly delegated to FullCalendar internally — so native is enough. |
| Python stdlib `zoneinfo` | `pytz` 2026.2 | Never. `zoneinfo` is the modern stdlib answer (PEP 615); `pytz` has known footguns with `localize()` vs constructor `tzinfo=` semantics. |
| APScheduler 3.11 (deferred to v2.0b) | Celery + Redis | Massive overkill for a single-user single-pod app. Adds a broker, a worker process, and ops complexity. NOT recommended even at 10x scale. |
| APScheduler 3.11 | APScheduler 4.x | 4.x requires a SQLAlchemy job store + event broker (asyncpg/Redis) per official docs. Wrong shape for us. |
| APScheduler 3.11 | System cron sidecar | Adds a deployment surface (cron daemon + container or VM cron). 3.11 in-process keeps the deployment unchanged. |

## What NOT to Use

| Avoid | Why | Use Instead |
|-------|-----|-------------|
| **`pytz`** | Pre-PEP-615 library; `tz.localize()` vs `datetime(tzinfo=tz)` discrepancy is a perennial source of off-by-an-hour bugs around DST. Python 3.12 ships `zoneinfo`. | `from zoneinfo import ZoneInfo`; pass to `datetime(tzinfo=...)` directly. |
| **`moment` / `moment-timezone` (frontend)** | In maintenance mode since 2020, large bundle, mutable API. | Native `Date` + `Intl.DateTimeFormat`; if we outgrow them, `date-fns 4.2` (immutable, tree-shakable). |
| **Celery / RQ / Dramatiq** | Multi-process task queues for a single-user app on a single VM. Adds Redis/RabbitMQ + a worker. | APScheduler 3.11 in-process (when v2.0b lands). |
| **APScheduler 4.x** | Requires a SQLAlchemy data store + event broker (asyncpg/Redis) — wrong infrastructure shape. | APScheduler 3.11 with `AsyncIOScheduler` + `MemoryJobStore`. |
| **`gcsa` (third-party Google Calendar wrapper)** | Adds an indirection over `google-api-python-client` without earning its keep at our usage scale (3-5 endpoints). | Use `google-api-python-client` directly. |
| **`react-dnd`** for the day-view grid | Conflicts with our existing `@dnd-kit` and FullCalendar's built-in interaction plugin already covers in-grid moves/resizes. | FullCalendar `@fullcalendar/interaction` for in-grid; `@dnd-kit` for cross-component drags from task list. |
| **LangChain / LangGraph for "plan a day" prompt orchestration** | TRACKING.md already locked this decision — agents are independent services sharing a DB, not orchestrated pipelines. | Plain `LiteLLMClient.complete()` calls with Pydantic-validated responses, same as extraction.py. |
| **OAuth proxy / Auth0 / Clerk** for the Google login | We're a single-user self-hosted app. The user installs once and pastes their `client_id`/`client_secret` into `.env`. No auth-as-a-service needed. | `google-auth-oauthlib` `Flow` with a callback at `/api/calendar/oauth/callback`. |
| **`google-cloud-scheduler`** | Requires GCP project setup + service account + IAM beyond what we have today; designed for Cloud Run / GKE workloads. | APScheduler in-process. |
| **A second DB / Redis for calendar event cache** | We have SQLite. Calendar events for one user across a 14-day window is < 1k rows. | One SQLAlchemy table; refresh on-demand + 15-min background sync once APScheduler lands. |

---

## Stack Patterns by Variant

**If v2.0a ships a single recurring job (e.g. "draft tomorrow's plan at 4am"):**
- Pull APScheduler 3.11 forward from v2.0b
- One `AsyncIOScheduler` in `app/main.py` lifespan; one job in `app/jobs/morning_replan.py`
- Idempotency: job writes a `time_blocks` draft only if no draft exists for tomorrow
- Why now: cheaper to add the lifespan-managed scheduler once than twice

**If v2.0a defers all scheduling to v2.0b:**
- Manual "draft my day" button in the UI calls the same function the cron will eventually call
- Same code path, same idempotency — just no clock trigger yet
- Recommended path: easier roadmap; planner correctness is testable without time

**If the user pushes back on adding 4 npm packages (FullCalendar core + 3 plugins):**
- All four are siblings shipped from the same repo at the same version, treated as one unit upstream
- Bundle impact: ~110 KB raw / ~35 KB gzipped — small relative to React 19 + Tailwind 4 baseline
- Skipping them means hand-rolling the grid (multi-phase cost) — recommend pushing back on the pushback

---

## Version Compatibility

| Package | Compatible With | Notes |
|----|----|----|
| `google-api-python-client@2.196.0` | `google-auth>=2.14.1`, Python 3.7+ | Already covered. |
| `google-auth-oauthlib@1.4.0` | `google-auth>=2.15`, `requests-oauthlib>=0.7.0` | Pulls `requests` transitively — that's fine; only used during the auth dance, not for runtime API calls (those go through `google-api-python-client`'s own `httplib2`). |
| `@fullcalendar/react@6.1.20` | React `^16.7-^19`, `@fullcalendar/core@~6.1.20` | All `@fullcalendar/*` plugin packages must match `~6.1.x`; **never** mix major versions across plugins. |
| `@fullcalendar/interaction@6.1.20` | `@fullcalendar/core@~6.1.20` | Plugins use HTML5 DnD; no `react-dnd` peer. |
| `APScheduler@3.11.2` (deferred) | Python 3.8+, optional `tzlocal` | `AsyncIOScheduler` integrates cleanly with FastAPI lifespan. |
| `google-auth@2.53.0` | already on path via `google-cloud-storage>=2.18` | Promote to explicit dependency when adding Calendar work. |

---

## Sources

- **Context7 `/googleapis/google-api-python-client`** — verified `events().list()` signature, OAuth flow patterns (HIGH)
- **Context7 `/googleapis/google-auth-library-python`** — verified `Credentials.from_authorized_user_info` / `to_json()` round-trip and refresh semantics (HIGH)
- **Context7 `/agronholm/apscheduler`** — verified `AsyncIOScheduler` + FastAPI lifespan integration; flagged that v4 docs assume SQLAlchemy data store + event broker (HIGH)
- **PyPI registry checked 2026-05-21** — `google-api-python-client 2.196.0`, `google-auth-oauthlib 1.4.0`, `google-auth 2.53.0`, `apscheduler 3.11.2` (HIGH)
- **npm registry checked 2026-05-21** — `react-big-calendar 1.19.4`, `@fullcalendar/react 6.1.20`, `@fullcalendar/timegrid 6.1.20`, `@fullcalendar/interaction 6.1.20`, `date-fns 4.2.1` (HIGH)
- **npm peer-dep inspection** — confirmed both calendar libraries support `react@^19` (HIGH)
- **Existing codebase** — `backend/pyproject.toml`, `frontend/package.json`, `backend/app/domains/tasks/models.py`, `backend/app/domains/wellbeing/*` (uses native `zoneinfo` / `datetime.UTC`, not `pytz`) (HIGH)
- **`docs/TRACKING.md`** — Phase 3 + 3.5 + 4 scope, 2026-04-28 decision against LangChain/LangGraph, 2026-05-05 OpenClaw note (read-only GCal stays direct in Phase 3) (HIGH)
- **`.planning/notes/next-milestone-daily-planner.md`** — confirmed APScheduler in-process leaning, idempotent jobs, manual-trigger HTTP endpoints (HIGH)

---

*Stack research for: v2.0a Daily Planner — Planning Layer*
*Researched: 2026-05-21*
*Confidence: HIGH on all version pins (registry-verified same day) and library choices (Context7-verified). MEDIUM on the "extend tasks vs. new time_blocks table" architectural call — flag for explicit user confirmation at roadmap time.*
