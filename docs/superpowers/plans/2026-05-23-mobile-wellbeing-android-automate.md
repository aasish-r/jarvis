# Mobile Digital Wellbeing — Android via Automate — Build Plan

**Spec (authoritative):** `docs/superpowers/specs/2026-05-22-mobile-wellbeing-android-automate-design.md`
**Browser pipeline (existing, extended):** `docs/superpowers/plans/2026-05-21-digital-wellbeing-v2-v3-build.md`

**User directive:** decide-and-proceed; do not block on questions. Validate locally; do not deploy.

---

## Why this doc exists

The browser wellbeing pipeline (V1–V3) is fully shipped. This plan adds Android as a second device kind on the **same pipeline** — same `wellbeing_*` tables, same ingest endpoint, same rollup engine, same `summary()` boundary. The capture client is **Automate (LlamaLab)** — no custom Android app built. Every existing surface (rail widget, AI grounding, journal enrichment) lights up automatically because they read through `summary()`.

---

## How to resume from this doc

1. Read this doc top to bottom.
2. Read the spec: `docs/superpowers/specs/2026-05-22-mobile-wellbeing-android-automate-design.md`
3. Skim `backend/app/domains/wellbeing/` — models, ingest, rollups, classifier, schemas, router, service.
4. Start at the first unchecked task in Waves, in order.
5. Tick checkboxes as you go and commit with `[wellbeing-android]` in the message footer.
6. When context reaches ~40%, append a progress update and stop.

---

## Architectural decisions (locked, do not relitigate)

### General

- **Same pipeline, not a parallel one.** Android is a device kind on the existing `wellbeing_*` tables. No "mobile" service, no separate endpoint.
- **`summary()` boundary unchanged.** Every surface reads through `summary()`; mobile data flows through it automatically.
- **Server-side allowlist filtering.** Automate sends all events; server drops non-allowlisted packages. Client doesn't need a copy of the allowlist.
- **Idempotent rollup recompute.** Same as browser: delete + rebuild for any touched `(date, key)`.
- **Natural key for dedup.** `(device_id, event_type, app_package, occurred_at)` — no UUIDs from client.

### Schema

- `wellbeing_events`: add `platform` (nullable, default 'web'), `app_package` (nullable), make `domain` nullable.
- `wellbeing_daily_rollups`: add `platform` (nullable), `app_package` (nullable). New unique index on `(user_id, date, platform, COALESCE(domain, app_package))`.
- `wellbeing_tracked_domains`: add `kind` (non-null default 'web'), `app_package` (nullable). New unique index on `(user_id, kind, COALESCE(domain, app_package))`.
- `wellbeing_devices`: **no change** — device kind is implied by events.
- Application-level invariant: exactly one of `(domain, app_package)` set per row.

### HTTP contract extensions

- `POST /api/wellbeing/events` gains per-request `platform` field. Mixed-platform batches rejected (422).
- New event types: `app_focused`, `app_blurred` (distinct from browser's `tab_focused`/`tab_blurred`).
- Per-event `app_package` required for Android; `domain` omitted. Regex: `^[a-zA-Z][a-zA-Z0-9_.]+$`, max 255.
- Response unchanged: `{"accepted": N, "skipped": M}`.
- Hard cap: 1000 events / 256 KB per request. Rate limit: 6 req/min/device.

### What NOT to do

- Do NOT add a `kind` column to `wellbeing_devices`. Implied from events.
- Do NOT attempt cross-platform aggregation ("Instagram total" across web+phone). V2.
- Do NOT capture in-app screen titles, notification bodies, or incognito-equivalent. Privacy-by-default.
- Do NOT bypass `summary()` — the boundary is the whole point.
- Do NOT touch the Chrome extension. It sends the same payload as before (no `platform` field needed; server defaults to `'web'`).

---

## Waves

### Wave 1 — Server schema + ingest (backend-only)

- [ ] **W1-T1 — Alembic migration: android device support**
  - Add `platform String(16)` nullable + `app_package String(255)` nullable to `wellbeing_events`
  - Make `wellbeing_events.domain` nullable (was non-null)
  - Backfill existing rows: `platform='web'`
  - Drop `ix_wellbeing_events_user_domain_occurred`, recreate it
  - Add new index `ix_wellbeing_events_user_app_pkg_occurred` on `(user_id, app_package, occurred_at)`
  - Add `platform String(16)` nullable + `app_package String(255)` nullable to `wellbeing_daily_rollups`
  - Drop unique index `ix_wellbeing_daily_rollups_user_date_domain`, recreate as `(user_id, date, platform, COALESCE(domain, app_package))` expression index
  - Add `kind String(16)` not-null default `'web'` + `app_package String(255)` nullable to `wellbeing_tracked_domains`
  - Drop unique index `ix_wellbeing_tracked_domains_user_domain`, recreate as `(user_id, kind, COALESCE(domain, app_package))`
  - Use `batch_alter_table` with `recreate='always'` (SQLite NULL-default safety from Phase 5 lesson)
  - File: `backend/alembic/versions/{hash}_wellbeing_android_device_support.py`

- [ ] **W1-T2 — Models: add new columns**
  - `wellbeing_events`: add `platform: Mapped[str | None]`, `app_package: Mapped[str | None]`, change `domain` to `Mapped[str | None]`
  - `wellbeing_daily_rollups`: add `platform: Mapped[str | None]`, `app_package: Mapped[str | None]`
  - `wellbeing_tracked_domains`: add `kind: Mapped[str]` (default `'web'`), `app_package: Mapped[str | None]`
  - Update `__table_args__` indexes to match migration
  - File: `backend/app/domains/wellbeing/models.py`

- [ ] **W1-T3 — Schemas: extend ingest payload**
  - `IngestBatch`: add `platform: Literal["web", "android"] | None = None` (top-level, defaults to `"web"` for backward compat)
  - `IngestEvent`: add `app_package: str | None = None`, make `domain` optional (`str | None = None`)
  - Add Pydantic `model_validator`: if `platform == "android"`, require `app_package`, reject `domain`/`title`. If `platform == "web"` or None, require `domain`.
  - Add `app_package` regex validation: `^[a-zA-Z][a-zA-Z0-9_.]+$`, max 255
  - `TrackedDomainResponse`: add `kind: str`, `app_package: str | None`
  - `TrackedDomainUpsert`: add `kind: str | None = None`, `app_package: str | None = None`
  - `SummaryByDomain`: add `platform: str | None`, `app_package: str | None`
  - `TopDistraction`: add `platform: str | None`, `app_package: str | None`
  - File: `backend/app/domains/wellbeing/schemas.py`

- [ ] **W1-T4 — Classifier: add Android package categories**
  - Add `ANDROID_PACKAGE_CATEGORIES` dict (top ~15 attention-relevant packages)
  - Rename/update `categorize()` → `classify(*, domain: str | None = None, app_package: str | None = None) -> str`
  - Maintain backward compat: keep existing `categorize(domain)` as a thin wrapper calling `classify(domain=domain)`
  - Add `ANDROID_SEED_PACKAGES` list (seed for first Android-device pairing)
  - File: `backend/app/domains/wellbeing/classifier.py`

- [ ] **W1-T5 — Ingest: route Android batches**
  - Add `app_focused` and `app_blurred` to `VALID_EVENT_TYPES`
  - Accept `platform` from `IngestBatch`, pass through to event creation
  - For android events: look up allowlist from `wellbeing_tracked_domains` where `kind='android'`
  - Use `app_package` instead of `domain` for Android events (allowlist key, event storage)
  - Add dedup: `INSERT ... ON CONFLICT DO NOTHING` on `(device_id, event_type, app_package, occurred_at)` — or programmatic check since SQLite doesn't have partial unique indexes easily
  - File: `backend/app/domains/wellbeing/ingest.py`

- [ ] **W1-T6 — Rollups: extend rollup key to include platform + app_package**
  - `recompute_rollups_for_dates`: bucket by `(domain or app_package)` — both paths produce rollup rows
  - Add Android session pairing: pair `app_focused` → `app_blurred` (simpler than browser — guaranteed pairs from UsageStatsManager)
  - Set `scroll_burst_count = 0` for Android rows (no scroll data from phone)
  - Rollup key: `(user_id, date, platform, COALESCE(domain, app_package))`
  - Use `classify(app_package=pkg)` for Android category assignment
  - File: `backend/app/domains/wellbeing/rollups.py`

- [ ] **W1-T7 — Router: validate Android batches + seed on first pairing**
  - `ingest_events_route`: pass `batch.platform` through; reject mixed-platform (422 if batch has `platform='android'` but events have `domain`)
  - `exchange_code_route` (or `linking.py`): on first Android device pairing, seed `wellbeing_tracked_domains` with `ANDROID_SEED_PACKAGES` for the user (kind='android')
  - Add `POST /api/wellbeing/domains` support for `kind='android'` + `app_package` (upsert by `(user_id, kind, app_package)`)
  - Add `GET /api/wellbeing/domains?kind=android` filter support
  - Audit log: `action_type='wellbeing_ingest_android'` for Android batches
  - File: `backend/app/domains/wellbeing/router.py`, `backend/app/domains/wellbeing/linking.py`

- [ ] **W1-T8 — Service (summary): surface Android rollups**
  - `summary()` already reads from `wellbeing_daily_rollups` — Android rows appear automatically
  - Extend `by_domain` aggregation to group by `(domain or app_package)` — include `platform` and `app_package` in each entry
  - `_by_hour_from_events`: extend to also find `app_focused`/`app_blurred` events, group by `(device_id, app_package)` for Android
  - `_top_titles`: skip for Android rows (no titles)
  - `top_distractions`: include Android apps, use `app_package` as identifier when `domain` is null
  - File: `backend/app/domains/wellbeing/service.py`

- [ ] **W1-T9 — Tests: full coverage of Android ingest + rollup path**
  - Test: ingest accepts Android batch (`platform='android'`, `app_focused`/`app_blurred` events with `app_package`)
  - Test: ingest rejects mixed-platform batch (422)
  - Test: ingest rejects Android event with `domain` set (422)
  - Test: ingest rejects Android event with invalid `app_package` regex
  - Test: allowlist filtering — non-tracked packages are skipped
  - Test: rollup correctness — paired `app_focused`/`app_blurred` → correct `active_seconds`
  - Test: rollup idempotency — re-ingest same events, rollup unchanged
  - Test: dedup — same `(device_id, event_type, app_package, occurred_at)` only stored once
  - Test: summary() returns Android app data in `by_domain` with `platform='android'`
  - Test: classifier returns correct category for known Android packages
  - Test: first Android device pairing seeds `wellbeing_tracked_domains` with `ANDROID_SEED_PACKAGES`
  - Test: backward compatibility — existing browser payloads (no `platform` field) still work
  - File: `backend/tests/domains/test_wellbeing_android.py`

### Wave 2 — Settings UI (frontend)

- [ ] **W2-T1 — API client: extend wellbeing types**
  - Add `kind`, `app_package` to `WellbeingTrackedDomain` type
  - Add `platform`, `app_package` to relevant response types
  - Add `listDomains` query param support for `?kind=android`
  - File: `frontend/src/api/wellbeing.ts`, `frontend/src/types/api.ts`

- [ ] **W2-T2 — WellbeingPanel: "Connect Android phone" section**
  - Add a new section below existing "Connect Browser" using same visual idiom (card with header + body)
  - Reuse existing `generateLinkCode` mutation — same pairing flow
  - Device name input pre-filled with "Android — Automate"
  - Show `.flo` file download link (static path: `/static/mobile/jarvis-android-wellbeing.flo`) after pairing
  - List paired Android devices (filter by events having `platform='android'`; or just show all devices — they're indistinguishable at device level, which is fine)
  - Each device row: name, last-seen time, revoke button (existing pattern)
  - paper.design tokens for spacing, colors, borders
  - File: `frontend/src/components/WellbeingPanel.tsx`

- [ ] **W2-T3 — Tracked-items list: kind badge + grouping**
  - Group tracked items by `kind`: "Web domains" section header, "Android apps" section header
  - Each row gets a `[Web]` or `[Android]` badge
  - For Android rows: show `app_package` as the identifier (or `app_label` from metadata if available later)
  - Add/remove domain form: add a `kind` selector (Web/Android) — when Android is selected, input label becomes "Package name" with placeholder `com.instagram.android`
  - File: `frontend/src/components/WellbeingPanel.tsx`

### Wave 3 — Automate flow (on-device, committed to repo)

- [ ] **W3-T1 — Verify Automate App-Statistics block output**
  - Install Automate on test device
  - Build a 3-block test flow: trigger → App Statistics since last hour → log output
  - Confirm output includes: `packageName`, `eventType` (1=FOREGROUND, 2=BACKGROUND), `timestampMs`
  - Document findings in `mobile/automate-research.md`
  - If only daily totals → restructure flow to send totals (design spec §Open Questions #5)

- [ ] **W3-T2 — Build the 14-block Automate flow**
  - Follow the spec's block-by-block description (§Automate flow)
  - Persistent variables: `JARVIS_BASE_URL`, `JARVIS_DEVICE_TOKEN`, `LAST_FLUSH_TS_MS`, `LAST_HTTP_STATUS`
  - 15-minute periodic trigger
  - App Statistics block: events since `LAST_FLUSH_TS_MS`
  - Build JSON payload mapping MOVE_TO_FOREGROUND→`app_focused`, MOVE_TO_BACKGROUND→`app_blurred`
  - HTTP POST to `/api/wellbeing/events` with Bearer token
  - Conditional: on 202 update `LAST_FLUSH_TS_MS`; on 401 show Toast
  - Export `.flo` file

- [ ] **W3-T3 — Test flow against live server**
  - Pair phone via Settings UI (generate code, exchange)
  - Run flow manually ("force flush")
  - Verify: events appear in DB, rollups computed, rail widget shows Android data
  - Test: network failure → `LAST_FLUSH_TS_MS` unchanged → next run retries
  - Test: token revocation → Toast appears
  - Test: large catch-up (stop flow for 2+ hours) → clean sync

- [ ] **W3-T4 — Commit flow + documentation to repo**
  - `mobile/jarvis-android-wellbeing.flo` — exported binary flow
  - `mobile/flow-description.md` — markdown source of truth (every block documented)
  - `mobile/android-automate-setup.md` — 8-step setup runbook with screenshots
  - `mobile/automate-research.md` — findings from W3-T1

### Wave 4 — End-to-end smoke + polish

- [ ] **W4-T1 — Full end-to-end validation**
  - Pair phone, leave flow running for 1+ day
  - Verify rail widget shows Android app data alongside browser data
  - Verify summary() returns both web and android rows
  - Force re-flush: confirm idempotency (no duplicate rollup entries)
  - Verify Settings UI: both device types listed, tracked items grouped

- [ ] **W4-T2 — Polish + edge cases**
  - Verify: browser-only user sees zero regressions (no `platform` field in their payload → defaults to 'web')
  - Verify: `data.app_label` from Automate (if available) stored in event JSON
  - Verify: rate limit (6 req/min/device) enforced — or add note if deferred
  - Tighten setup docs based on real setup experience
  - Final lint + test pass

---

## File inventory (all changes)

### Backend (modified)
- `backend/app/domains/wellbeing/models.py` — 3 new columns on 3 tables
- `backend/app/domains/wellbeing/schemas.py` — extended ingest + response schemas
- `backend/app/domains/wellbeing/classifier.py` — Android package categories + `classify()` API
- `backend/app/domains/wellbeing/ingest.py` — Android event routing + dedup
- `backend/app/domains/wellbeing/rollups.py` — extended rollup key + Android session pairing
- `backend/app/domains/wellbeing/router.py` — Android batch validation, seed on pairing, audit log
- `backend/app/domains/wellbeing/service.py` — summary() surfaces Android data
- `backend/app/domains/wellbeing/linking.py` — seed tracked domains on first Android pairing

### Backend (new)
- `backend/alembic/versions/{hash}_wellbeing_android_device_support.py` — migration
- `backend/tests/domains/test_wellbeing_android.py` — Android-specific test suite

### Frontend (modified)
- `frontend/src/api/wellbeing.ts` — extended types
- `frontend/src/types/api.ts` — type additions
- `frontend/src/components/WellbeingPanel.tsx` — Android section + tracked-items grouping

### New directory
- `mobile/` — Automate flow, documentation, setup runbook

---

## Success criteria (what must be TRUE when done)

1. An Android device paired via the existing 6-digit code flow can POST `app_focused`/`app_blurred` events to `/api/wellbeing/events` with `platform='android'` and `app_package`, and they persist to the DB.
2. Server-side allowlist filtering drops events for packages not in `wellbeing_tracked_domains` where `kind='android'` and `enabled=true`.
3. Rollup engine computes correct `active_seconds` and `opens_count` from paired `app_focused`→`app_blurred` events per `(date, app_package)`.
4. `summary()` returns Android app data alongside browser data — existing rail widget lights up with no frontend changes.
5. Settings UI shows a "Connect Android phone" panel with pairing flow and `.flo` download link.
6. Settings UI tracked-items list groups by `kind` and shows `[Web]`/`[Android]` badges.
7. Existing browser-only payloads (no `platform` field) continue working unchanged — zero regression.
8. The Automate `.flo` file is committed to `mobile/` with a setup runbook.
9. All tests pass (`make test`), all lints clean (`make lint`).
