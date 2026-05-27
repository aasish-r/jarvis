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
