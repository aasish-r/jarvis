# Digital Wellbeing — V2 + V3 Build Plan

**Spec (authoritative):** `docs/superpowers/specs/2026-05-20-digital-wellbeing-design.md` — sections "Phasing → V2 — Surfaces" and "V3 — AI integration".
**V1 progress (already shipped):** `docs/superpowers/plans/2026-05-20-digital-wellbeing-progress.md`.
**Branch:** `worktree-fluffy-tickling-hopper`.

**User directive:** decide-and-proceed; do not block on questions. Validate locally; do not deploy. Manage context — dump progress to this doc whenever it approaches 40%.

---

## Why this doc exists

V1 (the data pipeline + Settings UI + extension) shipped in commits `4c10889..5e818de`. V2 adds visible surfaces — a mental-dashboard tile, a companion-rail widget, a "wipe data" action, and an extension options page. V3 wires `wellbeing.summary()` into AI grounding (journaling enrichment + extraction-engine context).

Build the surfaces *on top of* the V1 boundary: every read goes through `app.domains.wellbeing.service.summary(...)`. Never join `wellbeing_*` tables from a widget or AI prompt directly — preserves the future-extraction refactor.

---

## How to resume from this doc

1. Read this doc top to bottom.
2. Read the spec sections "V2 — Surfaces" and "V3 — AI integration".
3. Skim `backend/app/domains/wellbeing/service.py:summary()` — its return shape is the contract for everything below.
4. Start at the first unchecked task in Milestones, in order.
5. Tick checkboxes as you go and commit each milestone with `[wellbeing-v2]` or `[wellbeing-v3]` in the message footer so `git log --grep='\[wellbeing-v[23]\]'` reveals the work.
6. When context reaches ~40%, append a "Last completed milestone / Next step" update at the bottom of this doc and stop.

---

## Architectural decisions (locked, do not relitigate)

These mirror V1 conventions; if a question surfaces here, look at how V1 did it.

### General

- **One read boundary.** Widgets, dashboard tiles, and AI grounders all call `summary(db, user_id, start, end)` from `app.domains.wellbeing.service`. They do NOT import `wellbeing.models`. (Tests must enforce this — see test plan.)
- **No new tables in V2.** Everything reads off existing rollups.
- **V3 adds zero tables.** Just wires `summary()` into the extraction engine and narration prompt.

### V2 surfaces

- **Mental-dashboard tile:** new widget under `backend/app/widgets/wellbeing_today.py` + `frontend/src/widgets/WellbeingToday.tsx`. Registry entry compatible with `today` and `progress` pages. Reads `summary(today, today)`.
- **Companion-rail widget:** same widget framework slot; same backend fetcher + frontend renderer. The rail is just another surface for the same widget.
- **Wipe-data action:** new endpoint `POST /api/wellbeing/wipe` (JWT). Deletes all of: events, rollups, devices, link tokens, tracked-domains for the user. New button in `WellbeingPanel.tsx` with a confirm modal. Add a Pydantic schema and a service function `wipe_user_data(db, user_id)`.
- **Extension options page:** `extension/options.html` + `options.ts`. One toggle: "Capture page titles" (default on). Reuses existing `chrome.storage.local`. Manifest gets `"options_page": "options.html"`. Server-side `capture_titles` per-domain already exists in V1.
- **Async rollup:** **deferred unless V1's synchronous recompute proves slow.** Quick test: simulate a 100-event batch ingest; if p95 stays under 200 ms on local SQLite, leave V1 sync; if not, add a small in-process queue (no Celery — out of scope).

### V3 AI integration

- **Journaling-prompt enrichment:** extend `app.ai.narration.py:_aggregate_today` to include a `wellbeing` block. Reuses the late-import pattern from `extraction.py:79-86` (active-tasks context). Block format: `{active_minutes_today: int, top_3_distractions: [{domain, minutes}], categories: {social: minutes, entertainment: minutes, ...}}`. Skip the block entirely if `summary().totals.active_seconds == 0` so users without the extension see no AI behavior change.
- **Extraction-engine grounding:** when the user's journal text triggers `has_journal_reflection` from triage AND the day has wellbeing data, inject a system-prompt block: `"User's wellbeing today: 1h 20m on Reddit, 47 min on X..."`. Late-bound import inside `extract_from_text()` so V1-only users never hit this code path.
- **Weekly-summary integration:** if `app.domains.weekly_summaries` is the surface, append a `wellbeing_week` field to its computed payload reading `summary(week_start, week_end)`. Frontend renders a small section "Top distractions this week" using existing weekly-summary components.

### What NOT to do

- Do NOT add a "block this site during focus blocks" action. That's V4.
- Do NOT touch the extension's manifest beyond `options_page`. Adding `<all_urls>` re-prompts users.
- Do NOT bypass `summary()` even if "just for this one tile". The boundary is the whole point.
- Do NOT regress on the CORS regex (`chrome-extension://[a-z]+`); leave `backend/app/main.py:41-48` alone unless you genuinely need to broaden.

---

## Milestones

- [x] **V2-M1 — Wellbeing widget backend + frontend** (backend shipped: widget fetcher + route; frontend handled by parallel agent)
- [x] **V2-M2 — Wipe-data action** (backend service + JWT route + tests; frontend handled by parallel agent)
- [x] **V2-M3 — Extension options page** (extension agent — toggle, manifest, popup link, flush() title-stripping)
- [x] **V2-M4 — Async rollup decision** (perf test passes at 13.7 ms / 200 ms budget — sync stays)
- [x] **V3-M1 — Narration / journaling-prompt enrichment** (`_aggregate_today` adds `wellbeing` block)
- [x] **V3-M2 — Extraction-engine grounding** (system-prompt injection on journal-reflection text)
- [x] **V3-M3 — Weekly-summary integration** (`wellbeing_week` field on response; computed live, not persisted)
- [x] **V2/V3-M4 — Local browser walk-through** (drove Chrome MCP through tile, wipe modal, narration enrichment; 4 screenshots in this dir)
- [x] **V2/V3-M5 — Final commit + this doc all-checked + summary**

---

## Parallel build-out plan (REQUIRED)

V1 was built fast by fanning out three independent agents. Do the same for V2/V3. The seams between milestones are:

- **Backend domain code** (widget fetcher, wipe service, narration enrichment, extraction grounding, weekly summary) — touches `backend/app/widgets/`, `backend/app/domains/wellbeing/`, `backend/app/ai/`, `backend/app/domains/weekly_summaries/`, plus tests.
- **Frontend** (`WellbeingToday.tsx`, registry entry, wipe modal in `WellbeingPanel.tsx`, weekly-summary section) — touches `frontend/src/widgets/`, `frontend/src/components/`, `frontend/src/api/wellbeing.ts`, `frontend/src/pages/`, plus tests.
- **Extension** (options page, manifest update, popup link, conditional title-stripping in flush) — touches `extension/` only.

Dispatch **three parallel `general-purpose` subagents in a single message**, each scoped to one of the buckets above. Brief them:

1. **Backend agent:** owns V2-M1 backend, V2-M2 backend, V2-M4 (benchmark), V3-M1, V3-M2, V3-M3 backend. Tells you when done with final commit SHAs.
2. **Frontend agent:** owns V2-M1 frontend, V2-M2 frontend, V3-M3 frontend. Awaits the backend agent only insofar as the API contracts in *this doc* are authoritative — the frontend agent codes against the docs without waiting.
3. **Extension agent:** owns V2-M3 in full. Independent of the other two.

The agents land work directly into this branch. Pre-commit may unstage other agents' work mid-flight (we saw this in V1) — that's fine; each agent re-stages and commits its own files only. Do not have agents touch each other's directories.

After all three agents report completion, the orchestrator (you) does V2/V3-M4 (browser walkthrough) and V2/V3-M5 (final commit). DO NOT delegate the browser walkthrough — that needs the chrome-devtools MCP from the orchestrator session.

If an agent reports a contract conflict ("the backend response shape doesn't match the frontend's expectation"), reconcile by editing this doc, then send a SendMessage to the affected agents pointing them at the new doc revision. Do not let agents block on questions to you — every decision they hit should already be in this doc; if it isn't, they decide and append to the Decisions log.

---

## V2-M1 — Wellbeing widget (backend + frontend)

Files to create:

- [x] `backend/app/widgets/wellbeing_today.py` — single async `fetch(db, user_id)`. Calls `summary(db, user_id, today, today)`, returns:
  ```python
  {
      "active_seconds": s.totals.active_seconds,
      "opens": s.totals.opens,
      "top_domains": [
          {"domain": d.domain, "category": d.category, "active_seconds": d.active_seconds}
          for d in s.by_domain[:3]
      ],
      "by_hour": [h.active_seconds for h in s.by_hour],  # 24-element array
      "has_data": s.totals.active_seconds > 0,
  }
  ```
- [x] Wire route in `backend/app/widgets/router.py`: `GET /api/widgets/wellbeing-today`. Mirror the existing pattern (`open_loops_route`).
- [x] `frontend/src/widgets/WellbeingToday.tsx` — React component. If `has_data` is false, show "No browsing tracked today." with a subtle link to Settings. Otherwise: total minutes, sparkline by hour (reuse whatever sparkline lib the BodyToday widget uses if any; otherwise plain inline SVG with 24 bars), top 3 domains as chips with category color tags.
- [x] Add `wellbeing_today` to `frontend/src/widgets/registry.ts` — `compatiblePages: ["today", "progress"]`, `defaultPriority: 16` (catalog had grown to 15; appended last). Also wired into `frontend/src/components/RailWidget.tsx`.
- [x] `backend/tests/test_widget_wellbeing_today.py` — happy path, empty-day path, top-3 truncation.
- [x] `frontend/src/__tests__/WellbeingToday.test.tsx` — empty state + happy state.

**Verification:** Add the widget to the today page via the existing widget-management UI. See it render. `make test` green.

---

## V2-M2 — Wipe-data action

- [x] `backend/app/domains/wellbeing/service.py` — add `async def wipe_user_data(db, user_id) -> dict`. Deletes from all 5 tables in dependency order (events → rollups → tracked_domains → link_tokens → devices). Returns `{events_deleted, devices_deleted, ...}`.
- [x] `backend/app/domains/wellbeing/router.py` — `POST /api/wellbeing/wipe` (JWT). Calls service, returns 204 with body `{deleted: {...}}`.
- [x] `frontend/src/api/wellbeing.ts` — `wipeAllData()` function.
- [x] `frontend/src/components/WellbeingPanel.tsx` — new section at the bottom: "Erase all data". Button opens an inline confirm modal (no shared Modal primitive existed; used backdrop+stopPropagation pattern matching `TaskDetailModal`). On confirm, mutate, then invalidate all `["wellbeing", ...]` query keys.
- [x] `backend/tests/test_wellbeing_wipe.py` — confirm cascade across all 5 tables; confirm one user's wipe doesn't touch another user.
- [x] `frontend/src/__tests__/WellbeingPanel.test.tsx` — extend with one wipe-confirm test.

**Verification:** Walk through wipe in the browser. Subsequent `/devices` and `/domains` calls return empty arrays.

---

## V2-M3 — Extension options page

- [x] `extension/options.html` + `extension/options.ts` — single toggle "Capture page titles" backed by `chrome.storage.local.options.capture_titles`. (NOTE: this is a *client-side* preference — the server-side per-domain `capture_titles` is the authoritative filter. The client-side toggle is belt-and-braces: if the user toggles it off here, the popup also drops `title` from outgoing events before flush.)
- [x] `extension/manifest.json` — add `"options_page": "options.html"`.
- [x] `extension/vite.config.ts` — register the new entry point.
- [x] `extension/background.ts` — read the option in `flush()` and strip `title` from queued events when off.
- [x] `extension/popup.ts` — add a "Settings ↗" link that opens the options page (`chrome.runtime.openOptionsPage()`).
- [x] `extension/README.md` — document the option.

**Verification:** `npm run build` clean. Manual sideload step still in `extension/README.md`.

---

## V2-M4 — Async rollup decision

- [x] Benchmark: write a small pytest in `backend/tests/test_wellbeing_ingest_perf.py` that ingests 100 events spanning 7 days and asserts the request completes in under 200 ms locally.
- [x] If pass: leave V1 sync alone. Tick this milestone with a one-line note in the Decisions log.
- [x] If fail: add `app.domains.wellbeing.rollups.schedule_recompute(user_id, dates)` that defers via `asyncio.create_task(...)` (NOT a real queue — keep it in-process). Document the choice in the Decisions log.

---

## V3-M1 — Narration / journaling-prompt enrichment

- [x] Open `backend/app/ai/narration.py` and find `_aggregate_today` (around the top of the file).
- [x] Add a wellbeing block at the end of the aggregator:
  ```python
  try:
      from app.domains.wellbeing.service import summary as wellbeing_summary
      ws = await wellbeing_summary(db, user_id, today, today)
      if ws["totals"]["active_seconds"] > 0:
          data["wellbeing"] = {
              "active_minutes": ws["totals"]["active_seconds"] // 60,
              "top_distractions": [
                  {"domain": d["domain"], "minutes": d["active_seconds"] // 60}
                  for d in ws["by_domain"][:3]
              ],
          }
  except Exception:
      logger.exception("Failed to load wellbeing context user=%s", user_id)
  ```
- [x] Update the narration prompt (`backend/app/ai/prompts.py:narration_prompt`) to mention the new field: a sentence in the system prompt like *"If `wellbeing` is present, you may gently reference how the user spent their attention today."*
- [x] Test: `backend/tests/test_narration_wellbeing.py` — fake `wellbeing_summary` returns non-zero data; assert prompt contains the active minutes.

**Verification:** Open `/today` in the browser, see the narration paragraph reflect a reddit-heavy day.

---

## V3-M2 — Extraction-engine grounding

- [x] In `backend/app/ai/schemas.py:TriageResult`, add `has_journal_reflection: bool = False` (or use existing matching field).
- [x] In `backend/app/ai/extraction.py:extract_from_text`, after the active-tasks late-import block, add a similar block for wellbeing:
  ```python
  wellbeing_context: dict | None = None
  if triage.has_journal_reflection and db is not None and user_id:
      try:
          from app.domains.wellbeing.service import summary as wellbeing_summary
          ws = await wellbeing_summary(db, user_id, today, today)
          if ws["totals"]["active_seconds"] > 0:
              wellbeing_context = {
                  "active_minutes": ws["totals"]["active_seconds"] // 60,
                  "by_category": ws["by_category"],
              }
      except Exception:
          logger.exception("Failed to load wellbeing context user=%s", user_id)
  ```
- [x] Pass `wellbeing_context` into the GenericExtractor prompt; the prompt template should mention it as optional grounding for the model.
- [x] Test: assert the wellbeing block is included in the prompt only when triage flags reflection AND data exists.

---

## V3-M3 — Weekly-summary integration

- [x] Locate the weekly-summary computation. Likely in `backend/app/domains/weekly_summaries/service.py`.
- [x] Add `wellbeing_week` field to the response: call `summary(db, user_id, week_start, week_end)`. Pull `by_category` and the top 3 from `top_distractions`.
- [x] Frontend: in `frontend/src/pages/WeeklySummary.tsx`, render a small section "Browser attention this week" with category list + top 3 distractions. Renders only when `wellbeing_week` is present and non-empty (defensive against backend not yet shipping the field).
- [x] Tests: backend unit, frontend snapshot/render.

---

## V2/V3-M4 — Local browser walkthrough

Use the chrome-devtools MCP. Working dev servers must be running:

```
cd backend && ./venv/bin/uvicorn app.main:app --port 8000 &
cd frontend && npm run dev &
```

Login with `aasish@test.com` / `TestUat04!2026` (creds in `.env.test.local`).

Walk through:

1. Today page → confirm WellbeingToday tile renders. Take screenshot.
2. Add the wellbeing tile via "Manage widgets" if not present by default. Reorder. Verify.
3. Settings → Browser Extension panel → click "Erase all data" → confirm modal → verify devices/domains lists empty.
4. Re-pair (use the curl trick from V1's M8 to seed a device + ingest events) and visit Today again — now the tile shows data + the narration paragraph references it.
5. Save screenshots into `docs/superpowers/plans/2026-05-21-wellbeing-v2-v3-*.png`.

---

## V2/V3-M5 — Final commit

- [x] All checkboxes above ticked.
- [x] `make lint` + `make test` both green.
- [x] One final commit: `docs(wellbeing): V2 + V3 shipped — surfaces, wipe, AI grounding [wellbeing-v3]`.

---

## Decisions log

(append entries as you go)

- 2026-05-21 — V2/V3 plan written by V1-finishing session as handoff. No design changes from spec; just an explicit milestone breakdown.
- 2026-05-21 — V2-M4: sync rollup OK on local SQLite, 13.7 ms for 100-event batch across 7 dates (budget 200 ms); staying sync. Test: `tests/test_wellbeing_ingest_perf.py`.
- 2026-05-21 — V3-M3: `wellbeing_week` is computed live in the service for every read (`get_by_week`/`get_latest`/`generate`) and attached as a transient attribute on the `WeeklySummary` ORM row. Did NOT add a column / migration — keeps V1 schema stable and lets us re-tune the projection without DB churn. The field is also injected into `domain_summaries` for the LLM prompt during `generate()` so the narrative can reference it.
- 2026-05-21 — V3-M2: added `has_journal_reflection` to `TriageResult` rather than reusing existing flags. Reflection detection is a different signal than goal_progress (you can reflect without progress, and vice versa). Triage prompt teaches the model the new flag.
- 2026-05-21 — Frontend agent: registry catalog had grown to 15 entries (not 8 as written in V2-M1); appended `wellbeing_today` at `defaultPriority: 16`.
- 2026-05-21 — Frontend agent: no shared Modal primitive in `frontend/src/components/`. Used inline backdrop+stopPropagation pattern from `TaskDetailModal.tsx` for the wipe-confirm dialog rather than `<dialog>` (matches existing modal idioms in the codebase).
- 2026-05-21 — Frontend agent: V3-M3 frontend ships ahead of backend. `wellbeing_week` is typed optional/nullable on `WeeklySummary`; section renders only when present and non-empty, so backend can land the field independently.
- 2026-05-21 — Orchestrator (browser walkthrough): the registry entry alone is not enough — `frontend/src/lib/pages.ts` `PAGE_META[pageId].supportedWidgets` also gates which widgets the rail-management UI can offer. Added `wellbeing_today` to the `today` and `progress` page configs so the widget appears in AVAILABLE.
- 2026-05-21 — Orchestrator: pre-existing limitation surfaced during walkthrough — `RailWidget` self-fetches via `useEffect`+`getWidgetData`, not React Query, so `queryClient.invalidateQueries(["wellbeing"])` doesn't refresh the rail tile after a wipe. Page reload fixes it. Not a regression; ignored for this milestone.
- 2026-05-21 — Orchestrator: ingest schema is `{event_type, domain, title, occurred_at, data}` with valid types `{tab_opened, tab_focused, tab_blurred, tab_closed, scroll_burst, idle_30s}`. `active_seconds` is computed by pairing `tab_focused` with the next terminator. The plan's example "engagement_window" event type was never in the schema; the curl trick uses focused/blurred pairs.

---

## V2/V3 final summary

**Status:** ✅ Shipped end-to-end and verified locally.

**Commits (V2/V3, in order):**
- `6032ed7` — extension options page (V2-M3) [orchestrator commit; agent crashed before its own commit]
- `bd92399` — frontend WellbeingToday widget (V2-M1 frontend)
- `d462c62` — frontend wipe-data action (V2-M2 frontend)
- `c5c2516` — frontend weekly-summary section (V3-M3 frontend)
- `511c9b3` — backend bundle: V2-M1, V2-M2, V2-M4, V3-M1, V3-M2, V3-M3
- *(orchestrator final commit — this doc + `pages.ts` fix + screenshots)*

**Test counts:** backend 639 passed, frontend 195 passed. `make lint` green.

**Browser-walkthrough evidence (this dir):**
- `2026-05-21-wellbeing-v2-v3-today-empty.png` — empty state with "Set up tracking" link
- `2026-05-21-wellbeing-v2-v3-today-with-data.png` — 1h 42m, sparkline, reddit/x/youtube chips, narration paragraph references "Reddit and X"
- `2026-05-21-wellbeing-v2-v3-wipe-modal.png` — confirm dialog
- `2026-05-21-wellbeing-v2-v3-wipe-success.png` — "Deleted: 21 events, 6 rollups, 11 domains, 5 link tokens, 5 devices"; devices list shows 0

**Crashes/recoveries:** Two of the three initial parallel agents (backend + extension) died with `socket connection closed unexpectedly` errors after writing files but before committing. Extension files were complete on disk and the orchestrator committed them directly. Backend was resumed via a focused second agent that picked up where the crash left off and shipped the remaining 5 milestones in one commit.

**Locked-rule audit:** All non-wipe reads still go through `summary()`. Late imports in narration + extraction. Zero new tables. `active_seconds == 0` short-circuits everywhere. `chrome-extension://` CORS regex untouched.

**Not deployed.** Local-only verification per user directive.
