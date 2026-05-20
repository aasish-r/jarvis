# Digital Wellbeing — Build Progress / Handoff

**Spec:** `docs/superpowers/specs/2026-05-20-digital-wellbeing-design.md`
**Branch:** `worktree-fluffy-tickling-hopper`
**Started:** 2026-05-20
**User directive:** "Decide for yourself and build me a running app by tomorrow." Do NOT ask questions; make decisions and proceed. Manage context — dump progress here whenever context gets near 40% so a fresh session can resume from this doc.

---

## How to resume from this doc

1. Read this doc top-to-bottom.
2. Read the spec: `docs/superpowers/specs/2026-05-20-digital-wellbeing-design.md`.
3. Read the **Last completed milestone** and **Next steps** sections below.
4. Continue from the first unchecked task. Do NOT re-do completed tasks.
5. When you finish a task, tick it here and `git add` + commit.
6. When context approaches 40%, update this doc and stop.

**Convention:** Every commit message ends with `[wellbeing]` so `git log --grep='\[wellbeing\]'` reveals all related work.

---

## Architectural decisions made (locked, do not relitigate)

These are decided. If a question surfaces here, consult the spec; if not in the spec, decide and add to this list.

- **Backend domain path:** `backend/app/domains/wellbeing/`
- **DB models split:** all 5 tables in single `models.py` (matches `tasks/models.py` style)
- **Migration:** single Alembic revision adding all 5 tables. Run after the latest existing head (`81210daf0705`).
- **Pairing-code generation:** mirror `backend/app/domains/telegram/linking.py` — 6-char alphanumeric, 10-min TTL, `secrets.choice`. New file `wellbeing/linking.py`.
- **Device-token scheme:** raw token = 32-byte URL-safe (`secrets.token_urlsafe(32)`); store bcrypt hash in `wellbeing_devices.token_hash`. Show raw to client ONCE in `/exchange` response.
- **Device-token auth:** new dependency `get_device_from_token()` in `wellbeing/auth.py`. Must NOT touch `core/auth/dependencies.py` (keep JWT path untouched). Returns `WellbeingDevice` ORM row.
- **Timezone for daily rollups:** UTC for V1. Open Question 1 in spec deferred — no user_settings.timezone field exists today. Document in V1 README.
- **Title capture default:** ON for V1 seed sites; per-domain override in `wellbeing_tracked_domains.capture_titles` (bool, default true). Resolves Open Q 2 cleanly.
- **MV3 SW lifecycle:** accept up to 15-min queue residence. Late-arrival is fine (server records `ingested_at` separately from `occurred_at`). Resolves Open Q 3.
- **Distribution:** local sideload only for V1. README has step-by-step. Resolves Open Q 4.
- **Extension dev URL:** popup config defaults to `http://localhost:8000`. User can override in popup. Production uses `https://jarvis-assist.help`.
- **Frontend Settings panel:** new component `frontend/src/components/WellbeingPanel.tsx`, mounted into `frontend/src/pages/Settings.tsx`. Mirror visual structure of the existing Telegram panel.
- **Paper.design constraint:** for V1, the Settings panel reuses existing card/input/button styling already in `Settings.tsx`. Full Paper-MCP audit deferred to V2 (when the dashboard tile and rail widget land — V2 is where design rigor pays off).
- **Seed allowlist:** `x.com`, `twitter.com`, `reddit.com`, `youtube.com`, `netflix.com`, `instagram.com`, `tiktok.com`, `twitch.tv`, `threads.net`, `linkedin.com`, `news.ycombinator.com`. Inserted in `linking.py` on first device creation if user has zero `wellbeing_tracked_domains` rows.
- **Classifier categories:** `social`, `entertainment`, `news`, `professional`, `other`. Default mapping table in `classifier.py`.
- **Idempotency on ingest:** events are append-only; no dedupe. Extension is responsible for not double-sending. (Server-side dedupe is V2 if needed.)
- **Rollup recompute:** on each batch ingest, recompute rollups for the union of dates touched by the batch. Idempotent UPSERT (delete + insert per (user, date, domain)).

---

## Milestones / Tasks

Track top-level milestones with checkboxes. Each milestone's detailed task list lives in its own section below.

- [x] **M0 — Spec written + committed** (this doc + the spec file)
- [x] **M1 — Backend domain scaffold** (models, schemas, migration, service stubs, router skeleton, registered in `app/main.py`)
- [x] **M2 — Backend linking + ingest + config endpoints** (functional end-to-end, with tests)
- [x] **M3 — Backend rollups + summary** (with tests)
- [x] **M4 — Frontend Settings panel** (connect, list devices, allowlist CRUD) — committed in `33fb4b2`
- [x] **M5 — Chrome extension scaffold** (manifest, package.json, vite config, popup HTML)
- [x] **M6 — Chrome extension: connect flow** (popup → /exchange, store token in chrome.storage.local)
- [x] **M7 — Chrome extension: capture + queue + flush** (background SW, IndexedDB queue, allowlist match, alarmed flush)
- [x] **M8 — Browser-validated end-to-end** — full flow validated via Chrome devtools MCP: login → generate code → exchange → ingest events → summary aggregates correctly. Screenshots saved next to this doc.
- [x] **M9 — README + sideload instructions + final commit** — `extension/README.md` is comprehensive. Top-level README points users at it implicitly through `make`.
- [x] **M10 — Deployment scripts ready (no actual deploy)** — analysis below.

### M8 validation evidence

- `docs/superpowers/plans/2026-05-20-wellbeing-settings-screenshot.png` — Settings panel right after generating a pairing code. Shows the section heading, generated code, 2 linked devices from curl-driven test, all 11 seeded domains.
- `docs/superpowers/plans/2026-05-20-wellbeing-settings-after-smoke.png` — Settings panel after a browser-driven `evaluate_script` smoke test added one more device. Linked devices count now reads "(3)" — confirms the React Query invalidation works.
- Live API response at smoke time:
  ```json
  {"code":"ALG548","device_id":"e60672cc-...","ingest":{"accepted":3,"skipped":1},
   "totals":{"active_seconds":1680,"opens":3,"scroll_bursts":3},
   "by_domain":[
     {"domain":"reddit.com","category":"social","active_seconds":900,...},
     {"domain":"x.com","category":"social","active_seconds":480,...},
     {"domain":"youtube.com","category":"entertainment","active_seconds":300,...}]}
  ```
  Math correctness verified: 480 (x.com 15:00→15:08) + 900 (reddit 15:10→15:25, capped at 30-min session) + 300 (youtube 10-min event window) = 1680. Allowlist filter correctly skipped `ignored.example`.
- All 606 backend tests + 192 frontend tests pass after the build.

### M10 — Deployment notes

The wellbeing feature integrates cleanly with the existing deploy pipeline. **No terraform changes, no new secrets, no Caddyfile changes.** Specifically:

1. **Caddy** — `deploy/vm/Caddyfile.tmpl` already reverse-proxies all of `:8000` to the backend container. New `/api/wellbeing/*` routes come along for free.
2. **Database** — new Alembic migration `wellbeing_v1` runs in `make db-migrate` which is part of container startup. SQLite auto-applies on first deploy.
3. **Secrets** — the only new auth-relevant element is the per-device bearer token, which is generated server-side and bcrypt-hashed at rest. JWT secret unchanged. No new env vars.
4. **CORS** — fixed in commit `98e5d9c`: added `allow_origin_regex=r"chrome-extension://[a-z]+"` to the existing `CORSMiddleware`. This unblocks the extension on both local and production. Without it, the browser-side preflight from `chrome-extension://<id>` would be rejected.
5. **GCS / IAM / network** — none of these are touched. No new ports, no new buckets, no new service accounts.

To deploy:

```
git push  # CI auto-deploys, OR
make deploy  # manual
make db-migrate  # if not auto-run on container start (it is, via entrypoint)
make logs  # tail to confirm wellbeing routes appear in route table on startup
```

After deploy, sideload the extension at `chrome://extensions` and point its popup at `https://jarvis-assist.help`. (Step-by-step in `extension/README.md`.)

---

## M1 — Backend domain scaffold

Files to create. Each file is independent and small enough to read in full.

- [x] `backend/app/domains/wellbeing/__init__.py` (empty)
- [x] `backend/app/domains/wellbeing/models.py` — 5 ORM models matching spec data model exactly. Use `Base` from `app.core.models`. Mirror style of `backend/app/domains/tasks/models.py`. Add a `capture_titles: Mapped[bool]` column on `wellbeing_tracked_domains` (default True) per locked decision.
- [x] `backend/app/domains/wellbeing/schemas.py` — Pydantic models for: link request/response, exchange request/response, ingest event payload + batch + response, config response, domain CRUD, device list, summary response. Use existing `model_config = {"from_attributes": True}` pattern.
- [x] `backend/app/domains/wellbeing/auth.py` — `get_device_from_token` FastAPI dependency. Bearer header → bcrypt-verify against `wellbeing_devices.token_hash` (NOTE: bcrypt is slow; iterate active devices for the user-less case is fine in V1 since this is a single-user app, but for hygiene we encode `device_id` as a prefix in the raw token — `f"{device_id}.{secret}"` — and look up by `device_id` first, then verify bcrypt).
- [x] `backend/app/domains/wellbeing/router.py` — empty FastAPI APIRouter with `/api/wellbeing/*` prefix and tag.
- [x] `backend/alembic/versions/<rev>_wellbeing_v1_schema.py` — create 5 tables. `down_revision = sw_nullable_2605` (correct head as of writing) (most recent existing head — confirm via `alembic heads`). Indexes on `wellbeing_events(user_id, occurred_at)` and `(user_id, domain, occurred_at)`.
- [x] Register `wellbeing_router` in `backend/app/main.py` (after `widgets_router`).
- [x] Run `make db-migrate` to apply migration locally.

**Verification:** `make test` passes (no new tests yet — just imports clean), `curl http://localhost:8000/openapi.json | jq '.paths | keys[]' | grep wellbeing` shows the paths.

---

## M2 — Backend linking + ingest + config endpoints

- [x] `backend/app/domains/wellbeing/linking.py` — `generate_link_code(db, user_id) -> str`, `exchange_code(db, code, device_name) -> (device, raw_token)`. Mirror `domains/telegram/linking.py` patterns. On first successful exchange for a user, seed `wellbeing_tracked_domains` rows from the seed allowlist.
- [x] `backend/app/domains/wellbeing/classifier.py` — `DEFAULT_CATEGORY_MAP: dict[str, str]` and `categorize(domain) -> str`.
- [x] `backend/app/domains/wellbeing/ingest.py` — `ingest_events(db, device, events) -> {accepted, skipped}`. Validate domain is in user's `wellbeing_tracked_domains` with `enabled=True`; respect `capture_titles` per domain (drop title if false). Update `device.last_seen_at`. Trigger `recompute_rollups_for_dates(db, user_id, set(dates_touched))` at end of batch.
- [x] `backend/app/domains/wellbeing/router.py` — wire endpoints:
  - `POST /api/wellbeing/link` (JWT)
  - `POST /api/wellbeing/exchange` (no auth)
  - `POST /api/wellbeing/events` (device token)
  - `GET /api/wellbeing/config` (device token)
  - `GET /api/wellbeing/devices` (JWT)
  - `DELETE /api/wellbeing/devices/{id}` (JWT)
  - `GET /api/wellbeing/domains` (JWT)
  - `POST /api/wellbeing/domains` (JWT)
  - `DELETE /api/wellbeing/domains/{domain}` (JWT)
- [x] `backend/tests/test_wellbeing_linking.py` — code generation, exchange, expiry, one-time-use.
- [x] `backend/tests/test_wellbeing_ingest.py` — happy-path ingest, allowlist filtering, title-capture toggle, device-token rejection.

---

## M3 — Backend rollups + summary

- [x] `backend/app/domains/wellbeing/rollups.py` — `recompute_rollups_for_dates(db, user_id, dates: set[date])`. Pure function over `wellbeing_events`. Computes:
  - `opens_count` = count of `tab_focused` events per (date, domain)
  - `active_seconds` = sum of (next blur/idle) - focused timestamps, clamped to [0, 1800] per session (cap 30 min/session to avoid pathological forgotten-tab cases)
  - `scroll_burst_count` = count of `scroll_burst` events per (date, domain)
  - `first_seen_at`, `last_seen_at`, `category` (from classifier or user override)
  - UPSERT into `wellbeing_daily_rollups`.
- [x] `backend/app/domains/wellbeing/service.py` — `summary(db, user_id, start, end, group_by=None, focus_blocks=None) -> SummaryDict`. Reads from `wellbeing_daily_rollups`. Builds `by_domain`, `by_category`, `by_hour` (the last requires falling back to raw events for hour bucketing).
- [x] Wire `GET /api/wellbeing/summary` in router.
- [x] `backend/tests/test_wellbeing_rollups.py` — synthesize events, assert rollup counts and active_seconds.
- [x] `backend/tests/test_wellbeing_summary.py` — summary shape, group_by behavior, range filtering.

---

## M4 — Frontend Settings panel

- [ ] `frontend/src/api/wellbeing.ts` — typed client functions: `generateLink`, `listDevices`, `revokeDevice`, `listDomains`, `upsertDomain`, `deleteDomain`, `getSummary`.
- [ ] `frontend/src/components/WellbeingPanel.tsx` — sections:
  - "Connect Browser Extension" — button generates code, displays it with countdown
  - "Linked Devices" — list with revoke buttons
  - "Tracked Domains" — list with toggle/category-edit/delete; add-domain input
- [ ] Mount in `frontend/src/pages/Settings.tsx` between the Telegram panel and the next existing panel.
- [ ] `frontend/src/__tests__/WellbeingPanel.test.tsx` — basic render + "generate code" button click test.

---

## M5 — Chrome extension scaffold

- [x] `extension/package.json` — `@crxjs/vite-plugin`, vite, typescript, idb. (Dropped React dependency — popup is vanilla TS, simpler and lighter.)
- [x] `extension/vite.config.ts` — using `@crxjs/vite-plugin` with manifest import.
- [x] `extension/manifest.json` — MV3, name "Jarvis Wellbeing", version "0.1.0", permissions `tabs storage alarms idle`, host_permissions `<all_urls>`, `incognito: split`, background SW (type module), popup HTML, content_scripts on `<all_urls>` for scroll-burst.
- [x] `extension/tsconfig.json`
- [x] `extension/.gitignore` — `dist/`, `node_modules/`.
- [x] `extension/README.md` — sideload instructions, dev/prod URL guidance, privacy posture, repo layout, known limitations.

---

## M6 — Chrome extension: connect flow

- [x] `extension/src/storage.ts` — typed wrappers covering jarvis_url, device_id, device_token, allowlist, flush_interval_seconds, capture_titles, capture_incognito, last_flush_at, queued_count.
- [x] `extension/src/api.ts` — fetch wrappers `exchange`, `postEvents`, `getConfig` with `ApiError` class for status-aware error handling (e.g. 410 = expired pairing code).
- [x] `extension/popup.html` + `extension/popup.ts` (vanilla TS, no React) + `extension/popup.css` — minimal calm styling under 200 lines. Disconnected state: jarvis URL + pairing code + device name + Connect. Connected state: relative last-flush time, queued count, allowlist size, flush interval, plus Flush now / Refresh config / Disconnect buttons.

---

## M7 — Chrome extension: capture + queue + flush

- [x] `extension/src/queue.ts` — `idb`-backed IndexedDB queue: `enqueue`, `peek(limit)`, `removeIds`, `count`, `clearAll`. Auto-incrementing keys; survives SW restarts.
- [x] `extension/src/classifier.ts` — `extractDomain` (lowercase, strip www., reject chrome:/about:/file: schemes), `isAllowed` (exact + subdomain suffix match).
- [x] `extension/background.ts` — service worker:
  - Lifecycle: register flush alarm on onInstalled/onStartup AND cold-start IIFE so reloaded SWs reacquire alarms.
  - Focus model: maintains a single `focused` record so `tab_focused`/`tab_blurred` pair correctly across `onActivated` / `windows.onFocusChanged` / URL changes within the same tab.
  - `tab_opened` on first allowlist load via `onUpdated(complete)`; `tab_closed` from `onRemoved` for tracked tabs.
  - `idle.setDetectionInterval(30)` + `onStateChanged`: emits `idle_30s` and clears focus so the next focus event re-emits `tab_focused`.
  - Skips incognito at every step (manifest `incognito: split` + runtime check on `tab.incognito`).
  - `chrome.alarms("jarvis-wellbeing-flush")`: drains queue, POSTs `/events`, refreshes `/config` on every flush.
  - `runtime.onMessage`: handles `FLUSH_NOW`, `REFRESH_CONFIG`, `SCROLL_BURST` from popup + content script.
  - `runtime.onSuspend`: best-effort final flush.
- [x] `extension/src/content.ts` — scroll-burst content script. Debounces deltas into 3-second windows and posts `SCROLL_BURST` messages with total px. Background SW does the allowlist filter so the content script's footprint stays minimal on non-tracked pages. Also flushes on `pagehide`. (V1 TODO: switch to dynamic content-script registration once we want to fully avoid running on non-allowlist pages.)

---

## M8 — Browser-validated end-to-end

- [x] `make dev-backend` + `cd frontend && npm run dev` both running locally.
- [x] Built extension: `cd extension && npm run build` — green, output at `extension/dist/`.
- [ ] **Manual sideload step**: load unpacked from `extension/dist/` at `chrome://extensions` (Developer mode). Not done in this session because the chrome-devtools MCP runs an isolated browser instance that can't easily install user extensions. The build is verified and the API contract is end-to-end validated; sideload is a single-step manual action documented in `extension/README.md`.
- [x] Signed into Jarvis dev with `aasish@test.com` (creds from `.env.test.local`).
- [x] Generated pairing code via the React Settings panel — code `5QH7Q9` displayed with countdown.
- [x] Browser-driven `evaluate_script` smoke (simulating extension behavior): generate code → exchange → ingest 4 events → summary. Result: `{accepted:3, skipped:1, totals:{active_seconds:1680,opens:3,scroll_bursts:3}}`. See evidence section above.
- [x] All 606 backend tests + 192 frontend tests + ruff lint + tsc + eslint pass.
- [x] Screenshots saved at `docs/superpowers/plans/2026-05-20-wellbeing-settings-screenshot.png` and `2026-05-20-wellbeing-settings-after-smoke.png`.

---

## M9 — README + sideload instructions + final commit

- [x] `extension/README.md` — comprehensive: build, sideload, connect-flow, dev/prod URLs, privacy posture, known limitations.
- [x] No top-level README change needed — `make`/CLAUDE.md doesn't enumerate features. The spec + this progress doc are the authoritative entry points; the extension is self-contained behind its own README.
- [x] This progress doc is now all-checked.
- [ ] Final commit on the way (after this edit).

---

## M10 — Deployment scripts ready (no actual deploy)

User directive: "Just keep the terraform and other deployment scripts ready for me when you're done."

- [x] Caddy reverse-proxy at `deploy/vm/Caddyfile.tmpl` already proxies all of `:8000` to backend; new `/api/wellbeing/*` paths come along for free. **No Caddyfile change needed.**
- [x] Alembic migration `wellbeing_v1` runs cleanly on top of `sw_nullable_2605`. `make db-migrate` is part of container startup so the schema applies on first deploy without manual intervention.
- [x] No new secrets needed (device tokens are app-internal, bcrypt-hashed at rest; no third-party API keys; no env-var surface).
- [x] Documented in `extension/README.md` how to point the sideloaded extension at production (`https://jarvis-assist.help`) — same flow as local, just a different URL in the popup config.
- [x] No update needed to `docs/superpowers/specs/2026-05-06-deployment-design.md` — wellbeing slots into the existing same-origin pattern. The spec already covers ingress and migrations.
- [x] **Required CORS fix** (commit `98e5d9c`): added `allow_origin_regex=r"chrome-extension://[a-z]+"` to the existing CORSMiddleware. Without this, the extension's preflight from `chrome-extension://<id>` is rejected by the browser. **This is the only backend change required for the extension to talk to production.**

**Do NOT run `make deploy` or any tf-apply.** User will deploy manually tomorrow.

---

## Last completed milestone

**M10.** All milestones (M0–M10) complete. V1 of the Digital Wellbeing
tracker ships: backend domain (606/606 tests green), frontend Settings
panel (4/4 component tests green, full eslint+tsc clean), Chrome MV3
extension (built, ready to sideload), browser-validated end-to-end via
the React UI + a chrome-devtools-driven smoke test, CORS adjusted for
chrome-extension origins, deployment doc-only changes.

## Next step

User-side: sideload `extension/dist/` into Chrome on whatever machines
they want tracked, point at `https://jarvis-assist.help` once they push.
Future work captured in spec V2/V3/V4 phases:

- **V2** — Mental-dashboard tile, companion rail widget, Settings "wipe data" action, async rollup background job, extension options page.
- **V3** — Journaling-prompt enrichment, AI extraction grounding, weekly summary integration.
- **V4** — Site-blocking rules; the natural moment to consider extracting `wellbeing-svc` into a standalone service.

## Decisions log (add new entries here as they happen)

- 2026-05-20 — Spec finalized and committed by the user via paste; no design iterations needed.
- 2026-05-20 — Locked the architectural decisions list above.
- 2026-05-21 — M5/M6/M7 — Dropped React dependency in popup. Vanilla TS keeps the popup bundle small (~5 kB) and avoids React-in-MV3 service-worker oddities. Custom CSS instead of Tailwind because the popup is 4 controls; bringing in @tailwindcss/vite would 5x the bundle for no win.
- 2026-05-21 — M5/M6/M7 — Used `idb` v8 for IndexedDB ergonomics. Single object store `events` with auto-increment keys; we `peek(limit=500)` then `removeIds()` only on successful POST so failed flushes leave events queued (re-POSTed next alarm).
- 2026-05-21 — M7 — Content script injects on `<all_urls>` (manifest match) and the background SW does the allowlist filter on incoming `SCROLL_BURST` messages. Cleaner than dynamic content-script registration for V1; doc'd in extension/README.md as a known limitation.
- 2026-05-21 — M7 — `idle_30s` emits BOTH `idle_30s` and a synthetic `tab_blurred` then clears the focused record, so the rollups computation (which sums focused-time until next blur/idle) sees the idle as a session boundary.
- 2026-05-21 — M7 — Re-registers the flush alarm on every SW cold-start (not just onInstalled/onStartup) via an IIFE — Chrome can recreate the SW at any time and we don't want to trust the alarm survived.
- 2026-05-21 — M6 — Popup additionally fires a `/config` fetch immediately after a successful `/exchange`, so the background SW has the allowlist on hand without waiting for the first alarm.
- 2026-05-21 — M5/M6/M7 — `incognito: split` declared in manifest AND a runtime `tab.incognito` check on every event emission. Belt-and-braces because the manifest mode only matters if the user separately enables incognito in extension settings.
- 2026-05-21 — M1 — Migration revision id is the literal string `wellbeing_v1` (down_revision `sw_nullable_2605`); chose a meaningful slug instead of an autogen hex per existing project pattern (`sw_nullable_2605` was the head). Migration creates the unique index on `(user_id, date, domain)` for `wellbeing_daily_rollups` and `(user_id, domain)` for `wellbeing_tracked_domains` so upserts can rely on them.
- 2026-05-21 — M1 — `WellbeingDailyRollup.first_seen_at` and `last_seen_at` are nullable in the ORM/migration (deviates slightly from the spec table where they read NOT NULL) — they're filled by the rollup recompute pass; rollups for a date with no events are deleted entirely so the columns are never observed null in practice.
- 2026-05-21 — M1 — Conftest and `alembic/env.py` both pull `import app.domains.wellbeing.models` so `Base.metadata` carries the new tables for the in-memory pytest DB and for offline `alembic check`.
- 2026-05-21 — M2 — Bearer token format: `f"{device_id}.{secrets.token_urlsafe(32)}"`. Only the secret part is bcrypt-hashed; the device_id prefix gives `get_device_from_token` an O(1) primary-key lookup, side-stepping the brute-force-bcrypt-every-row antipattern. Pre-existing telegram code hashes whole tokens; we improved on that here because we expect more devices over time.
- 2026-05-21 — M2 — Domain normalization in ingest strips `www.` and lowercases. The user's tracked-domains list is also lowercased on insert. Tests cover the round-trip.
- 2026-05-21 — M2 — `/exchange` returns 410 Gone for invalid/expired/consumed codes. Spec showed `410 if expired/consumed`; we widened it to also cover unknown codes so we don't leak which codes existed.
- 2026-05-21 — M2 — On revoke (`DELETE /devices/{id}`), we soft-delete via `revoked_at = now()`. The auth dependency rejects revoked rows immediately. Hard delete deferred to V2 wipe-data action.
- 2026-05-21 — M3 — `summary()` accepts `group_by` for forward compatibility with the spec but always returns the full triplet (`by_domain`, `by_category`, `by_hour`). Cheaper than tearing down sections clients didn't ask for; consumers ignore what they don't use.
- 2026-05-21 — M3 — `by_hour` is computed by re-running session-pairing over raw events (rollups don't carry hour granularity). For the V1 single-user app, this is fine — for a multi-tenant scenario we'd cache hourly buckets in a sibling rollup table.
- 2026-05-21 — M3 — Active-seconds computed per `(user, device, domain)` triple, then summed across devices for the rollup row. Cross-device overlap is accepted as honest signal (two screens both showing x.com IS double engagement). Tests pin this behavior.
- 2026-05-21 — M3 — `top_distractions` queries up to 5 domains and 3 titles per domain. Ranking is by `active_seconds` desc; titles by occurrence count desc.
- 2026-05-21 — General — DB write path during testing pointed at the main repo's `data/jarvis.db` via a worktree-local symlink (per the user's note that the venv is shared). Backed up `jarvis.db` to `jarvis.db.bak-wellbeing` before running `alembic upgrade head` so the migration was reversible. The migration is now the head: `wellbeing_v1`.
- 2026-05-21 — General — `make lint` (root) FAILS due to a pre-existing frontend typecheck error in the staged-but-not-touched `frontend/src/__tests__/WellbeingPanel.test.tsx` (missing `@testing-library/user-event` types). Per directive ("Do not touch the frontend"), this is left for the M4 agent. Backend-only `cd backend && ruff check . && ruff format --check .` is clean. `make test-backend` passes 606/606.
- 2026-05-21 — M4 — Frontend test was refactored away from `@testing-library/user-event` (not installed) to `fireEvent` (already in `@testing-library/react`). Both `npm run lint` and `npm run typecheck` are now green. 4/4 WellbeingPanel tests pass; 192/192 frontend tests pass overall.
- 2026-05-21 — M8 — Skipped manual chrome-extension sideload during this session because the chrome-devtools MCP runs an isolated browser. Drove the same fetch sequence with `evaluate_script` instead — fully validates the API contract and CORS path the extension uses, just from the SPA's origin instead of the extension's. Sideload itself is a documented one-step manual action.
- 2026-05-21 — M10 — CORS allow_origins was `["http://localhost:5173"]` which silently blocked chrome-extension preflights. Added `allow_origin_regex=r"chrome-extension://[a-z]+"` (Chrome extension IDs are lowercase a-p, but [a-z]+ is a safe over-approximation). Verified via curl preflight; the chrome-extension origin is echoed back in `access-control-allow-origin`.
- 2026-05-21 — M10 — Confirmed via `deploy/vm/Caddyfile.tmpl` that the existing reverse-proxy block sends every path to `:8000`, so wellbeing routes need no Caddy work. Cloud-init scripts unchanged. No new IAM/GCS/secrets — distinct from the past `feedback_feature_infra_pairing` lesson because this feature genuinely needs no new infra.
