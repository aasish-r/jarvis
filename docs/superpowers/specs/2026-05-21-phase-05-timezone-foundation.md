# Phase 05: Timezone Foundation

**Status:** ARCHIVED — completed 2026-05-21
**Milestone:** v2.0a Daily Planner — Planning Layer
**Requirements:** FOUND-01, FOUND-02, FOUND-03
**Plans:**
- [Plan 01 — Helper foundation](../plans/2026-05-21-phase-05-timezone-foundation-p01.md)
- [Plan 02 — Wellbeing tz-aware rollups](../plans/2026-05-21-phase-05-timezone-foundation-p02.md)
- [Plan 03 — Refactor 12 today() call sites](../plans/2026-05-21-phase-05-timezone-foundation-p03.md)

> **Migrated from `.planning/milestones/v2.0a-phases/05-timezone-foundation/`** — original GSD artifacts merged below.

## Goal

Establish a single source of truth for "today" in the Jarvis backend so every v2.0a-adjacent code path (planner, AI, wellbeing rollups, today-page widgets) honors the user's local day rather than the server's UTC day.

## Success Criteria

1. User has a `timezone` field on their account (IANA name, NOT NULL DEFAULT `Asia/Kolkata`) — schema is future-proof for multi-region without further migration; no Settings UI in this phase.
2. Every v2.0a "today"-bucket call site uses `today(db, user_id)` from `app/core/time.py` — not `date.today()` or `datetime.utcnow().date()`.
3. Wellbeing rollups bucket correctly when the user's tz is non-UTC (regression test for `Asia/Kolkata` passes — IST is +5:30 from UTC, so every test is non-trivially non-UTC).

## Cross-cutting Constraints

- JWT exp, audit timestamps, expires_at/revoked_at, completed_at, last_seen_at REMAIN UTC and are NOT touched (per CONTEXT D-09).

## Context & Decisions

# Phase 5: Timezone Foundation - Context

**Gathered:** 2026-05-21
**Status:** Ready for planning

<domain>
## Phase Boundary

Establish a single source of truth for "today" in the Jarvis backend so every v2.0a-adjacent code path (planner, AI, wellbeing rollups, today-page widgets) honors the user's local day rather than the server's UTC day.

**In scope:**
- `users.timezone` column (IANA name, NOT NULL DEFAULT `Asia/Kolkata`)
- Canonical `today(user_id) → date` helper at `app/core/time.py`
- Companion `day_bounds(user_id, d) → (start_utc, end_utc)` helper for rollup math
- Refactor of every user-facing `date.today()` call site to the helper (planner-adjacent + wellbeing + rail-widgets)
- Wellbeing rollup re-bucket migration: existing `wellbeing_daily_rollups` rows recomputed under the user's tz
- Regression tests proving wellbeing rollups bucket correctly when user's tz is non-UTC

**Out of scope (explicitly):**
- Settings UI to change timezone (not needed; India-only deployment, no signup flow)
- IANA dropdown / typeahead picker / region grouping
- Multi-timezone migration story (single-user, single-region for v2.0a)
- DST handling beyond what `zoneinfo` already provides for `Asia/Kolkata` (IST has no DST)
- JWT `exp` math in `core/auth/service.py` — already correctly UTC per RFC 7519
- Audit-log timestamps — UTC is the spec
- Test fixtures' frozen-clock setups — they stay UTC

</domain>

<decisions>
## Implementation Decisions

### Scope reframing (from discussion)
- **D-01:** **App is India-only for the foreseeable future.** This collapses the original FOUND-01 scope from "configurable IANA timezone with Settings UI" to "single-deployment-region with a config-shaped column for future-proofing." The FOUND-03 regression test becomes meaningful (Asia/Kolkata is +5:30 from UTC, every test is non-trivially non-UTC), but no Settings page is built in this phase.

### Schema
- **D-02:** Add `users.timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata'` via a single Alembic migration. Atomic, no two-step nullable-then-alter dance — single-user SQLite doesn't need migration hygiene theatre.
- **D-03:** Default applies to existing user (one row) and any future signup. No backfill script — column DEFAULT does it.

### Helper API
- **D-04:** Two narrow module-level functions in `app/core/time.py`:
  - `today(user_id: str) → date` — bare date for the 80% case (filtering, "for today" lookups)
  - `day_bounds(user_id: str, d: date) → tuple[datetime, datetime]` — `(start_utc, end_utc)` for rollup window math
- **D-05:** Both are `async def` and take `db: AsyncSession` as first arg, matching the codebase's service-function convention. Final signature: `today(db, user_id) → date` and `day_bounds(db, user_id, d) → (datetime, datetime)`.
- **D-06:** **Read `users.timezone` on every call.** No caching layer, no FastAPI request-scoped state. Single-user app, hot SQLite cache, microsecond cost. Keeps the helper free of cache-invalidation risk and matches the "no caching for user-scoped data" pattern that already exists.
- **D-07:** Implementation uses `zoneinfo.ZoneInfo(user.timezone)` — stdlib, no new dependency.

### Refactor surface (call sites)
- **D-08:** Refactor **all 12 user-facing "today"-bucket call sites**, including rail-widgets:
  - `backend/app/ai/narration.py:24, 112` (line 112: `datetime.now()` for `week_ago` — make it tz-correct)
  - `backend/app/ai/extraction.py:48, 101`
  - `backend/app/ai/insights.py:22`
  - `backend/app/ai/extractors/meal.py:22, 34`
  - `backend/app/ai/extractors/generic.py:31, 50`
  - `backend/app/domains/tasks/service.py:188, 211` (line 211: `datetime.now(UTC) - timedelta(days=BOARD_WINDOW_DAYS)` — review if it's a "today"-bucket cutoff or pure UTC arithmetic; refactor only if user-facing)
  - `backend/app/domains/tasks/router.py:125` (`today=str(date.today())` passed to parser)
  - `backend/app/domains/wellbeing/rollups.py:51, 171` (`_day_bounds()` and `computed_at`)
  - `backend/app/domains/wellbeing/ingest.py:102` (`device.last_seen_at` — leave; UTC timestamp is correct)
  - `backend/app/widgets/yesterday.py`, `momentum.py`, `streak.py`, `body_today.py`, `task_backlog_peek.py`, `task_patterns.py`, `open_goals.py`, `wellbeing_today.py` — all 8 widgets
- **D-09:** **Do NOT touch:**
  - `backend/app/core/auth/service.py:23` — JWT `exp` is RFC 7519 UTC, not a "today" decision
  - `backend/app/domains/wellbeing/linking.py:65, 113` and `router.py:119` — `expires_at` / `revoked_at` are UTC-correct timestamps
  - `backend/app/domains/wellbeing/ingest.py:102` — `last_seen_at` is a UTC timestamp
  - `backend/app/domains/tasks/service.py:81, 123` — `completed_at` is a UTC timestamp
  - Test fixtures with frozen-clock setups
  - Anywhere `datetime.now(UTC)` is used purely for arithmetic on absolute time (durations, expirations, audit timestamps)

  **Rule for downstream:** refactor *user-facing "today"-bucket decisions*, not all date arithmetic. A blanket find-and-replace on `date.today()` is correct; a blanket find-and-replace on `datetime.now(UTC)` would regress correct UTC-only code.

### Wellbeing FOUND-03 regression
- **D-10:** **Re-bucket historical rollups under the user's tz.** `wellbeing/rollups.py::_day_bounds()` becomes `_day_bounds(user_tz, d)` and uses the user's tz to compute the start/end UTC instants for an IST day.
- **D-11:** Migration strategy: after the schema migration adds `users.timezone`, run `recompute_rollups()` for every (user, date) range that has events. The function is already idempotent and UPSERTs — calling it across the historical range is the safest backfill. Implement as a one-shot data migration in the same Alembic revision file (or an immediately-following one).
- **D-12:** **Regression test (FOUND-03 acceptance):** add a test that ingests two events at `2026-01-15T18:30:00Z` (= `2026-01-16T00:00:00 IST`) and `2026-01-15T18:00:00Z` (= `2026-01-15T23:30:00 IST`) for an `Asia/Kolkata` user and asserts the rollup table has rows for `2026-01-15` and `2026-01-16` (NOT a single row for `2026-01-15` UTC-bucketed).

### Helper file structure (set the precedent)
- **D-13:** New file: `backend/app/core/time.py`. Module-level functions only (no class). Named exports.
- **D-14:** Add a one-line module docstring: "Canonical user-tz helpers. All v2.0a code paths that bucket by 'today' MUST use these — not `date.today()` (server-local) or `datetime.now(UTC).date()` (UTC). Auth tokens and audit timestamps stay UTC."
- **D-15:** Add a `ruff` `noqa`-friendly grep target for future PR-review: any new `date.today()` or `datetime.now().date()` outside `app/core/time.py` and `tests/` should fail review. (Not a CI check this phase — convention only. Codify in CLAUDE.md or a follow-up PR.)

### Claude's Discretion
- Exact ordering of files in the refactor commit(s) — group as logical units (helper-add commit, then per-area refactor commits, then migration commit) rather than one giant diff.
- Whether `recompute_rollups()` lives in `wellbeing/rollups.py` already (it does, idempotent) or needs a new `recompute_all_rollups_for_user()` wrapper for the migration — implementer's call.
- Test file layout: extend `backend/tests/test_wellbeing_rollups.py` for FOUND-03 vs. add `backend/tests/test_core_time.py` for the helper itself — implementer's call. Recommend both.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Roadmap & requirements (locked)
- `.planning/ROADMAP.md` §"Phase 5: Timezone Foundation" — goal, success criteria, "depends on: nothing"
- `.planning/REQUIREMENTS.md` §Foundation — FOUND-01, FOUND-02, FOUND-03 (re-scope per D-01: drop user-facing tz selection, keep column + helper + wellbeing regression)
- `.planning/STATE.md` §"Key decisions locked at roadmap time" — bullet "Phase 5 (Timezone Foundation) gates every other phase in v2.0a"

### Pitfalls research (the "why")
- `.planning/research/PITFALLS.md` §"Pitfall 2: Timezone bugs from Jarvis having no `user.timezone` field" — explains why this phase is project-killer-gate; PITFALLS' tuple-helper recommendation is *not* adopted (D-04 chose two narrow helpers instead)

### Existing code (the surface to refactor)
- `backend/app/core/models.py:13-28` — `User` model where `timezone` column is added
- `backend/app/domains/wellbeing/rollups.py:51-54, 171` — `_day_bounds()` UTC-only assumption that FOUND-03 demands we revise
- `backend/app/domains/wellbeing/rollups.py` recompute path — idempotent, becomes the migration's data-backfill engine
- `backend/app/domains/tasks/service.py:188` — first non-wellbeing call site users hit (board view)
- `backend/app/ai/narration.py:24` — daily narration "today" anchor; visible to user
- `backend/app/ai/extraction.py:48, 101` — extraction's "today" anchor; affects auto-commit dates from Telegram captures

### Conventions
- `backend/CLAUDE.md` — domain rules, async patterns, model conventions
- `CLAUDE.md` (root) — "All DB records scoped by user_id — never query without it"; alembic migration commands
- `.planning/codebase/CONVENTIONS.md` §"Function Design" — `db: AsyncSession` first arg, `user_id: str` second, async everywhere

### v1.5 prior-art (don't reinvent)
- `backend/app/domains/wellbeing/rollups.py` — `_ensure_utc()` and the "store UTC, render local" discipline already lives here; the new helper extends, doesn't replace, this discipline

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`recompute_rollups()` in `wellbeing/rollups.py`** — already idempotent, UPSERTs by `(user_id, date, domain)`. The wellbeing re-bucket migration calls it across historic dates rather than writing custom backfill SQL.
- **`_ensure_utc(dt)` helper in `wellbeing/rollups.py:45-48`** — proves the codebase already understands "store UTC, render local." The new `day_bounds()` helper extends this discipline; doesn't fight it.
- **Alembic in `backend/alembic/`** — migration tooling already wired up. Add column + run `recompute_rollups()` in the same revision (or back-to-back revisions).
- **`zoneinfo` (Python 3.12 stdlib)** — already available; no `pytz` install needed.

### Established Patterns
- Service functions: `db: AsyncSession` first, `user_id: str` second, async throughout — `today()` and `day_bounds()` follow this exactly.
- Module-level helpers in `app/core/` (auth, db, models, logging) — `time.py` slots in alongside.
- "Read user row per request" — codebase has no caching layer for user-scoped data; D-06 keeps that consistent.

### Integration Points
- Every refactored call site goes from `date.today()` → `await today(db, user_id)`. Tests using `freeze_time` may need to add a tz arg or re-anchor the freeze; check fixtures.
- AI extractors that already accept an optional `today=` kwarg (`meal.py:22, 34`, `generic.py:31, 50`) keep the kwarg for test injection but the default becomes `await today(db, user_id)` instead of `date.today()`.
- Rail-widget signature is `fetch(db, user_id) → dict`. Already takes `db` and `user_id` — refactor is mechanical.

</code_context>

<specifics>
## Specific Ideas

- **"App is only going to be in India for now"** — user's exact framing. Drives the IST default and the no-Settings-UI scope cut. Treat any future "we want to support multiple regions" as a v2.X discussion that will reuse this column without schema change.
- The user noted auth doesn't have the bug; reaffirms the "refactor user-facing 'today' decisions, not all date arithmetic" rule encoded in D-09.

</specifics>

<deferred>
## Deferred Ideas

- **Settings UI for timezone selection** — not needed in v2.0a. Revisit when/if a second deployment region appears. Column already exists; UI is the only missing piece.
- **CI grep check enforcing `date.today()` is only used in `app/core/time.py` and `tests/`** — D-15 codifies it as convention; convert to a CI rule in a follow-up phase if drift is observed.
- **Multi-user / multi-tz support** — single-user app for the entire project; explicit out-of-scope per `PROJECT.md`. Column exists; logic doesn't need to change.
- **DST-aware test cases** — `Asia/Kolkata` has no DST. If we ever support a DST timezone, add a March/November transition test then.

</deferred>

---

*Phase: 5-Timezone Foundation*
*Context gathered: 2026-05-21*

## Discussion Log

# Phase 5: Timezone Foundation - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-21
**Phase:** 5-Timezone Foundation
**Areas discussed:** Refactor scope, Phase shape (India-only reframing), Helper API signature, Helper caching strategy, Wellbeing FOUND-03 regression strategy, Refactor surface (call sites), Migration shape

---

## Gray-area selection

| Option | Description | Selected |
|--------|-------------|----------|
| Helper API shape | today(user_id) signature, sync/async, where it lives | |
| Refactor scope (migration footprint) | How many of the 12 date.today() call sites to touch | ✓ |
| Timezone seeding & Settings UX | How does existing user get a tz, IANA picker shape | |
| Wellbeing rollup migration | Re-bucket vs go-forward-only vs lazy recompute | |

**User's choice:** Refactor scope (migration footprint)
**Notes:** User selected only one area; downstream questions emerged from the answer chain.

---

## Refactor scope — initial framing

| Option | Description | Selected |
|--------|-------------|----------|
| Planner-adjacent + wellbeing only | tasks/service.py, ai/*, wellbeing/{rollups,ingest}; leave 8 rail-widgets on date.today() | |
| Everything except auth & tests | All 12+ sites including rail-widgets | |
| Strictly planner-adjacent (planner phases only) | Only sites Phase 9+ will call; leave wellbeing as-is | |

**User's choice:** "Actually don't need to think a lot about timezones. App is only going to be in India for now"
**Notes:** This collapsed the entire phase's premise — pivoted to a single-region implementation. None of the original three options applied; downstream questions were re-derived from the new framing.

---

## Phase shape (India-only reframing)

| Option | Description | Selected |
|--------|-------------|----------|
| Hardcoded IST constant + helper | No users.timezone column; ZoneInfo('Asia/Kolkata') as module constant | |
| users.timezone column with IST default, no UI | Schema slot for future multi-region; helper reads column; no Settings UI | ✓ |
| Skip Phase 5 entirely — just patch call sites | No helper, inline zoneinfo at each site | |

**User's choice:** users.timezone column with IST default, no UI
**Notes:** Keeps the FOUND-01 architectural contract (the column exists for future-proofing) while dropping the user-facing tz selection complexity. Wellbeing FOUND-03 regression test stays meaningful because Asia/Kolkata is +5:30 from UTC.

---

## Helper API signature

| Option | Description | Selected |
|--------|-------------|----------|
| today(user_id) → date | Bare date for the 80% case; companion day_bounds() for rollup math | ✓ |
| today(user_id) → (date, start_utc, end_utc, tz_name) | PITFALLS-recommended tuple; one call has all info | |
| Class-based: UserClock(user_id).today() / .day_bounds(d) | OO API; lets you cache tz lookup across methods | |

**User's choice:** today(user_id) → date (Recommended)
**Notes:** Most existing call sites only need a date; tuple form would force `today(uid)[0]` everywhere. Two narrow functions is more idiomatic for the codebase.

---

## Helper caching strategy

| Option | Description | Selected |
|--------|-------------|----------|
| Read users.timezone every call | Single async DB hit per call; matches existing patterns | ✓ |
| Read once per request, cache on FastAPI request state | Avoid N hits in hot paths; adds infra | |
| Module-level LRU cache keyed by user_id | Sticky across requests; risk of staleness if tz changes | |

**User's choice:** Read users.timezone every call (Recommended)
**Notes:** Single-user SQLite app; user row is hot in cache; cost is microseconds. Avoids cache-invalidation risk and matches the codebase's "no caching for user-scoped data" pattern.

---

## Wellbeing FOUND-03 regression strategy

| Option | Description | Selected |
|--------|-------------|----------|
| Re-bucket rollups under IST | _day_bounds() takes user_tz; backfill migration recomputes existing rows | ✓ |
| Tz-parameterized rollups; backfill = nuke + recompute | Same as #1 but truncate rollup table and rebuild from event log | |
| No re-bucket; document the seam | Old rollups stay UTC-bucketed; new ones IST-bucketed | |

**User's choice:** Re-bucket rollups under IST (Recommended)
**Notes:** Aligns with the "app is India-only" reality. Existing recompute_rollups() is idempotent — used as the migration's backfill engine.

---

## Refactor surface (call sites)

| Option | Description | Selected |
|--------|-------------|----------|
| Planner-adjacent + wellbeing | Refactor 8 files; leave 8 rail-widgets on date.today() | |
| Everything except auth & tests | Refactor all 12 user-facing sites including rail-widgets | ✓ |
| Planner-adjacent only — leave wellbeing alone | Skip wellbeing rollup refactor | |

**User's choice:** Option 2 — "and why not auth?"
**Notes:** User pushed back on the auth exclusion. Claude explained: `core/auth/service.py:23` uses `datetime.now(UTC) + timedelta(days=...)` for JWT `exp`, which is RFC 7519 UTC by spec — not a "today" decision. Auth has no `date.today()` calls; refactoring it would actively regress the spec. The principle locked in CONTEXT.md as D-09: "refactor user-facing 'today'-bucket decisions, not all date arithmetic."

---

## Migration shape

| Option | Description | Selected |
|--------|-------------|----------|
| Alembic migration: add column NOT NULL DEFAULT 'Asia/Kolkata' | Single statement, atomic | ✓ |
| Two-step: nullable column + backfill + alter | Standard migration hygiene | |
| Nullable column, code defaults to IST when null | Safest DDL; one-line helper fallback | |

**User's choice:** Alembic migration: add column NOT NULL DEFAULT 'Asia/Kolkata' (Recommended)
**Notes:** Single-user SQLite; no multi-row backfill concern. Atomic add-with-default is fine.

---

## Wrap-up gate

| Option | Description | Selected |
|--------|-------------|----------|
| Write CONTEXT.md now | Decisions tight; foundation phase, low ambiguity | ✓ |
| Discuss test plan / acceptance criteria | Spell out FOUND-03 integration tests + UAT bar | |
| Discuss helper file structure | Settle app/core/time.py home, sibling helpers, future-bug prevention | |

**User's choice:** Write CONTEXT.md now (Recommended)

---

## Claude's Discretion

- Exact ordering of refactor commits (helper-add → per-area refactor → migration)
- Whether `recompute_rollups()` is called directly from the migration or wrapped in `recompute_all_rollups_for_user()`
- Test file layout: extend `test_wellbeing_rollups.py` for FOUND-03 vs. add new `test_core_time.py` for the helper itself

## Deferred Ideas

- Settings UI for timezone selection (not needed in v2.0a; revisit when/if a second region is added)
- CI grep check enforcing `date.today()` is only used in `app/core/time.py` and `tests/`
- Multi-user / multi-tz support (out of scope project-wide)
- DST-aware test cases (`Asia/Kolkata` has no DST)
