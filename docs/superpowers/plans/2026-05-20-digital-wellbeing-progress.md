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
- [ ] **M1 — Backend domain scaffold** (models, schemas, migration, service stubs, router skeleton, registered in `app/main.py`)
- [ ] **M2 — Backend linking + ingest + config endpoints** (functional end-to-end, with tests)
- [ ] **M3 — Backend rollups + summary** (with tests)
- [ ] **M4 — Frontend Settings panel** (connect, list devices, allowlist CRUD)
- [ ] **M5 — Chrome extension scaffold** (manifest, package.json, vite config, popup HTML)
- [ ] **M6 — Chrome extension: connect flow** (popup → /exchange, store token in chrome.storage.local)
- [ ] **M7 — Chrome extension: capture + queue + flush** (background SW, IndexedDB queue, allowlist match, alarmed flush)
- [ ] **M8 — Browser-validated end-to-end** (load extension, pair, verify events land in DB)
- [ ] **M9 — README + sideload instructions + final commit**
- [ ] **M10 — Deployment scripts ready (no actual deploy)** — terraform/cloud-init updates, Caddy notes, secret keys, sideload doc for prod URL.

---

## M1 — Backend domain scaffold

Files to create. Each file is independent and small enough to read in full.

- [ ] `backend/app/domains/wellbeing/__init__.py` (empty)
- [ ] `backend/app/domains/wellbeing/models.py` — 5 ORM models matching spec data model exactly. Use `Base` from `app.core.models`. Mirror style of `backend/app/domains/tasks/models.py`. Add a `capture_titles: Mapped[bool]` column on `wellbeing_tracked_domains` (default True) per locked decision.
- [ ] `backend/app/domains/wellbeing/schemas.py` — Pydantic models for: link request/response, exchange request/response, ingest event payload + batch + response, config response, domain CRUD, device list, summary response. Use existing `model_config = {"from_attributes": True}` pattern.
- [ ] `backend/app/domains/wellbeing/auth.py` — `get_device_from_token` FastAPI dependency. Bearer header → bcrypt-verify against `wellbeing_devices.token_hash` (NOTE: bcrypt is slow; iterate active devices for the user-less case is fine in V1 since this is a single-user app, but for hygiene we encode `device_id` as a prefix in the raw token — `f"{device_id}.{secret}"` — and look up by `device_id` first, then verify bcrypt).
- [ ] `backend/app/domains/wellbeing/router.py` — empty FastAPI APIRouter with `/api/wellbeing/*` prefix and tag.
- [ ] `backend/alembic/versions/<rev>_wellbeing_v1_schema.py` — create 5 tables. `down_revision = sw_nullable_2605` (correct head as of writing) (most recent existing head — confirm via `alembic heads`). Indexes on `wellbeing_events(user_id, occurred_at)` and `(user_id, domain, occurred_at)`.
- [ ] Register `wellbeing_router` in `backend/app/main.py` (after `widgets_router`).
- [ ] Run `make db-migrate` to apply migration locally.

**Verification:** `make test` passes (no new tests yet — just imports clean), `curl http://localhost:8000/openapi.json | jq '.paths | keys[]' | grep wellbeing` shows the paths.

---

## M2 — Backend linking + ingest + config endpoints

- [ ] `backend/app/domains/wellbeing/linking.py` — `generate_link_code(db, user_id) -> str`, `exchange_code(db, code, device_name) -> (device, raw_token)`. Mirror `domains/telegram/linking.py` patterns. On first successful exchange for a user, seed `wellbeing_tracked_domains` rows from the seed allowlist.
- [ ] `backend/app/domains/wellbeing/classifier.py` — `DEFAULT_CATEGORY_MAP: dict[str, str]` and `categorize(domain) -> str`.
- [ ] `backend/app/domains/wellbeing/ingest.py` — `ingest_events(db, device, events) -> {accepted, skipped}`. Validate domain is in user's `wellbeing_tracked_domains` with `enabled=True`; respect `capture_titles` per domain (drop title if false). Update `device.last_seen_at`. Trigger `recompute_rollups_for_dates(db, user_id, set(dates_touched))` at end of batch.
- [ ] `backend/app/domains/wellbeing/router.py` — wire endpoints:
  - `POST /api/wellbeing/link` (JWT)
  - `POST /api/wellbeing/exchange` (no auth)
  - `POST /api/wellbeing/events` (device token)
  - `GET /api/wellbeing/config` (device token)
  - `GET /api/wellbeing/devices` (JWT)
  - `DELETE /api/wellbeing/devices/{id}` (JWT)
  - `GET /api/wellbeing/domains` (JWT)
  - `POST /api/wellbeing/domains` (JWT)
  - `DELETE /api/wellbeing/domains/{domain}` (JWT)
- [ ] `backend/tests/test_wellbeing_linking.py` — code generation, exchange, expiry, one-time-use.
- [ ] `backend/tests/test_wellbeing_ingest.py` — happy-path ingest, allowlist filtering, title-capture toggle, device-token rejection.

---

## M3 — Backend rollups + summary

- [ ] `backend/app/domains/wellbeing/rollups.py` — `recompute_rollups_for_dates(db, user_id, dates: set[date])`. Pure function over `wellbeing_events`. Computes:
  - `opens_count` = count of `tab_focused` events per (date, domain)
  - `active_seconds` = sum of (next blur/idle) - focused timestamps, clamped to [0, 1800] per session (cap 30 min/session to avoid pathological forgotten-tab cases)
  - `scroll_burst_count` = count of `scroll_burst` events per (date, domain)
  - `first_seen_at`, `last_seen_at`, `category` (from classifier or user override)
  - UPSERT into `wellbeing_daily_rollups`.
- [ ] `backend/app/domains/wellbeing/service.py` — `summary(db, user_id, start, end, group_by=None, focus_blocks=None) -> SummaryDict`. Reads from `wellbeing_daily_rollups`. Builds `by_domain`, `by_category`, `by_hour` (the last requires falling back to raw events for hour bucketing).
- [ ] Wire `GET /api/wellbeing/summary` in router.
- [ ] `backend/tests/test_wellbeing_rollups.py` — synthesize events, assert rollup counts and active_seconds.
- [ ] `backend/tests/test_wellbeing_summary.py` — summary shape, group_by behavior, range filtering.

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

- [ ] `extension/package.json` — `@crxjs/vite-plugin`, vite, typescript, react (popup only).
- [ ] `extension/vite.config.ts` — using `@crxjs/vite-plugin` with manifest import.
- [ ] `extension/manifest.json` — MV3, name "Jarvis Wellbeing", version "0.1.0", permissions `tabs storage alarms idle`, host_permissions `<all_urls>` (V1 simplification — see spec note), background `service_worker: dist/background.js`, popup HTML, action default_title.
- [ ] `extension/tsconfig.json`
- [ ] `extension/.gitignore` — `dist/`, `node_modules/`.
- [ ] `extension/README.md` — sideload instructions: `cd extension && npm install && npm run build && load unpacked from extension/dist/`.

---

## M6 — Chrome extension: connect flow

- [ ] `extension/src/storage.ts` — typed wrappers around `chrome.storage.local`: `{ jarvis_url, device_id, device_token, last_flush_at, queued_count }`.
- [ ] `extension/src/api.ts` — fetch wrapper. `exchange(code, deviceName)`, `postEvents(events)`, `getConfig()`. Reads `jarvis_url` + `device_token` from storage.
- [ ] `extension/popup.html` + `extension/popup.tsx` — minimal Tailwind UI:
  - If not connected: input for pairing code + jarvis URL + device name; "Connect" button → calls `/exchange` → stores token.
  - If connected: shows "Connected to {jarvis_url}" + last flush time + queued count + "Disconnect" button.

---

## M7 — Chrome extension: capture + queue + flush

- [ ] `extension/src/queue.ts` — IndexedDB ops: `enqueue(event)`, `drain() -> events[]`, `count()`. Use `idb` package for ergonomics.
- [ ] `extension/src/classifier.ts` — `extractDomain(url) -> string | null` (handles `chrome://`, `about:`, file URLs → null). `isAllowed(domain, allowlist)`.
- [ ] `extension/background.ts` — service worker:
  - On install: register `chrome.alarms` flush every N min (from config; default 15).
  - On `chrome.tabs.onActivated`, `onUpdated`, `onRemoved`: emit `tab_focused`, `tab_blurred`, `tab_opened`, `tab_closed` for allowlist domains.
  - On `chrome.idle.onStateChanged` → emit `idle_30s` if applicable.
  - On `chrome.alarms.onAlarm("flush")`: drain queue, POST to `/events`, on failure leave items in queue.
  - On startup: call `/config`, store allowlist, drain any pre-existing queue.
- [ ] `extension/src/content.ts` — content script for scroll-burst detection; only injected on allowlist hosts (V1: skip if dynamic host_permissions are too painful — log a TODO).

---

## M8 — Browser-validated end-to-end

- [ ] `make dev` running.
- [ ] Build extension: `cd extension && npm run build`.
- [ ] Load unpacked from `extension/dist/`.
- [ ] Sign into Jarvis dev (use test creds from `.env.test.local`).
- [ ] Generate pairing code in Settings.
- [ ] Paste in extension popup → see "Connected".
- [ ] Visit `https://x.com`, scroll, switch tabs.
- [ ] Wait for flush (or trigger manually via popup button — add a "Flush now" button for dev).
- [ ] Query `GET /api/wellbeing/summary?start_date=...&end_date=...` and confirm rows present.
- [ ] Take screenshot of Settings panel + sample summary response, paste paths/timestamps here.

---

## M9 — README + sideload instructions + final commit

- [ ] `extension/README.md` — final form with screenshots.
- [ ] Update top-level `README.md` (or `CLAUDE.md`) with one-line note about wellbeing extension.
- [ ] Update this progress doc to all-checked.
- [ ] Final commit + summary message.

---

## M10 — Deployment scripts ready (no actual deploy)

User directive: "Just keep the terraform and other deployment scripts ready for me when you're done."

- [ ] Confirm new wellbeing endpoints are reachable through existing Caddy reverse-proxy config (path-based, all under `/api/*` — no Caddyfile change needed; verify in `deploy/Caddyfile`).
- [ ] Confirm new Alembic migration runs cleanly on prod (it will, on next deploy — `make db-migrate` runs in container start).
- [ ] No new secrets needed (device tokens are app-internal; bcrypt salt is fine; no third-party API keys).
- [ ] Document in `extension/README.md` how to point the sideloaded extension at production (`https://jarvis-assist.help`) — same flow as local, just different URL in popup config.
- [ ] Update `docs/superpowers/specs/2026-05-06-deployment-design.md` reference notes if anything changed.

**Do NOT run `make deploy` or any tf-apply.** User will deploy manually tomorrow.

---

## Last completed milestone

M0 — Spec written. Awaiting M1 start.

## Next step

Begin M1 — backend domain scaffold. Recommend dispatching a subagent for the full M1+M2+M3 sequence (backend is mostly mechanical) while a second subagent does M5+M6+M7 (extension is independent of backend internals beyond the API contract). M4 (frontend) depends on M1+M2 finishing first, so it goes after.

## Decisions log (add new entries here as they happen)

- 2026-05-20 — Spec finalized and committed by the user via paste; no design iterations needed.
- 2026-05-20 — Locked the architectural decisions list above.
