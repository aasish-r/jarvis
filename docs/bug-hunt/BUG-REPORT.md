# Jarvis bug hunt — 2026-05-26

Comprehensive bug hunt against `https://jarvis-assist.help` (production), reproduced locally where possible. Run from the `prancy-soaring-creek` worktree.

## Summary

| | Count |
|---|---|
| Bugs found | 16 |
| Fixed in this branch | 8 |
| Documented for follow-up | 8 |
| Backend tests | 690 pass |
| Frontend tests | 257 pass |
| Lint / typecheck | clean |

## Method

1. Logged in as the test user (`aasish@test.com`) on prod and listed every API route from `openapi.json`.
2. Fanned out 5 parallel sub-agents — one per domain cluster (tasks; nutrition+foods; wellbeing+sleep+mental+journal; goals+settings+widgets+misc; capture/extraction) — each hitting prod with the JWT and reporting back.
3. In parallel, drove the prod UI in Chrome via the chrome-devtools MCP, grabbing console errors / failed requests / screenshots for `/`, `/journal`, `/goals`, `/tasks`, `/fitness`, `/progress`, `/weekly-summary`, `/guidelines`, `/settings`.
4. Reproduced every finding against a local backend (port 8765 running the worktree code) before fixing.
5. After fixing, re-ran the local API checks to confirm the fix and re-ran the full backend + frontend test suites.

Screenshots from the prod walkthrough live in `docs/bug-hunt/screenshots/`.

---

## Fixed in this branch

### 1. Task `priority` accepts any integer (e.g. -3, 0, 99, 999)

**Severity:** medium.
**Where:** `backend/app/domains/tasks/schemas.py`.
**Repro (prod or local):**
```
POST /api/tasks {"title": "x", "priority": -3}  →  200 OK, persisted as priority=-3
```
The project specification says priority is 1–5 but `TaskCreate.priority: int = 3` had no bound. The Tasks UI rendered `P-3`, `P0`, `P99`, `P999` on prod from real persisted rows.
**Fix:** added `Field(ge=1, le=5)` to `TaskCreate.priority` and `TaskUpdate.priority`.
**Verify:** out-of-range values now 422 with a clear message; `priority=4` happy-path still works.

### 2. Task `title` accepts empty string and unbounded length

**Severity:** medium.
**Where:** same schemas.
**Repro:**
```
POST /api/tasks {"title": ""}              →  200 OK
POST /api/tasks {"title": "x" * 5000}      →  200 OK
```
Empty-title tasks render as blank cards. A 5000-char title overflows the layout (saw on prod board view: a giant `xxxxx…` title that broke the right rail and notices widgets too).
**Fix:** added `Field(min_length=1, max_length=500)` to title in `TaskCreate`/`TaskUpdate`.

### 3. Goal `name` accepts empty string and unbounded length

**Severity:** medium.
**Where:** `backend/app/domains/goals/schemas.py`.
**Repro:** prod has a real goal whose name is ~17,000 `x` characters. It blew out the goals list, the open-goals widget, the momentum widget, and the tasks-page notices rail — every place a goal name renders.
**Fix:** added `Field(min_length=1, max_length=200)` to `GoalCreate.name` and `GoalUpdate.name`.

### 4. Nutrition log accepts negative kcal / macros / water

**Severity:** medium (data integrity).
**Where:** `backend/app/domains/nutrition/schemas.py`.
**Repro:**
```
PATCH /api/nutrition/logs/{id} {"total_kcal": -500}  →  200 OK, persisted
```
Also accepted absurdly large numbers (`99999999999`) and `NaN` (silently coerced to null).
**Fix:** added `Field(ge=0)` to `total_kcal`, `total_protein_g`, `total_carbs_g`, `total_fat_g`, `total_fiber_g`, and `water_ml` on both `NutritionCreate` and `NutritionUpdate`. Did **not** add an upper bound — wanted to land the guardrail without picking arbitrary maxima; happy to add `le=` later if you want a number.

### 5. Frontend uses UTC date instead of local date

**Severity:** high (user-visible — every dashboard shows the wrong day after midnight UTC).
**Where:** 14 files used `new Date().toISOString().slice(0, 10)`, which is UTC.
**Repro:** at 02:03 IST on 2026-05-26, the journal page fetched `/api/journal/2026-05-25` (404), the fitness dashboard fetched `?date=2026-05-25`, today's-meals showed yesterday, etc. Anyone east of UTC sees the wrong day for ~5h every night.
**Fix:**
- Added a `todayLocalIso()` helper to `frontend/src/lib/dates.ts` (alongside the existing `formatLocalDate`).
- Replaced the UTC pattern in: `hooks/useJournal.ts`, `pages/Fitness.tsx`, `pages/Journal.tsx`, `components/DateStrip.tsx`, `components/DayMealsList.tsx`, `components/BoardCard.tsx`, `components/MealDatePicker.tsx`, `components/TaskBoard.tsx`, `widgets/CheatBudget.tsx`, `widgets/JarvisNotices.tsx`. (Test fixtures left as-is — they don't drive the UI.)
**Verify:** the local dev frontend, hitting the worktree backend, requested `/api/fitness/dashboard?date=2026-05-26` and `/api/fitness/meals?date=2026-05-26` at 02:21 IST.

### 6. WeeklySummary page hits a wrong URL (`/weekly-summaries` plural) → 404

**Severity:** medium (page is broken).
**Where:** `frontend/src/api/weekly-summary.ts`.
**Repro:** Visit `/weekly-summary` on prod → console has a 404 for `/api/weekly-summaries/latest`. Backend route is `/api/weekly-summary/latest` (singular).
**Fix:** updated both URLs in `weekly-summary.ts` from `/weekly-summaries` → `/weekly-summary`.

### 7. Today page hardcodes "Good evening." in loading and error states

**Severity:** low (cosmetic, but contradicts itself).
**Where:** `frontend/src/pages/Today.tsx`.
**Repro:** Open `/` at 09:00 → "Good evening." flashes for ~200ms before the narration loads with the real greeting. At 02:03 IST the narration's own greeting also said "Good morning" because the server-side narration is using a UTC-derived hour.
**Fix:** added a `timeOfDayGreeting()` helper that buckets the user's local hour into morning/afternoon/evening/late-night, and used it as the loading + error fallback. Verified at 02:21 IST renders **"Late night, friend."**

> **Server-side narration time-of-day** (the `greeting` and `narration` text from `/api/narration/today`) appears to use the server's UTC clock. I did *not* change the server here because there's a `users.timezone` column already wired up and a "Phase 5 timezone foundation" migration — the right fix is to thread `current_user.timezone` into narration, which is a bigger change and warranted a separate PR. **See open question §F below.**

### 8. UI overflow / truncation for absurdly long names

**Severity:** mitigated by the length caps in #2/#3, not a separate code change.
**Why I didn't add CSS truncation:** the prod test data exists because there was no length cap; once #2/#3 land and the existing rows are pruned, the layout stops blowing out. If you want defense-in-depth (`break-words`, `truncate`), it's a small follow-up — I left it out of this branch to keep the diff focused on the data-integrity fixes.

---

## Documented (not fixed)

### A. Intermittent 500 on PATCH/DELETE/COMPLETE for `/api/tasks/{id}`

**Severity:** high.
**Source:** tasks API agent — saw 6 of 9 DELETE calls 500 on first try and succeed on retry. PATCH and `/complete` showed the same one-shot 500 → retry-200 pattern.
**My read:** smells like a race in the request session — possibly a stale SQLAlchemy instance from a sibling request, or aiosqlite contention under uvicorn's threadpool. Not reproducible on a quiet local backend; likely needs concurrent load to surface.
**Why I didn't fix:** no clean repro, and the candidate fixes (session scoping, retry middleware, switching from threadpool to a serialized writer) are each a meaningful change. **Left for you** — I'd want to attach a logger that captures the request_id and full traceback before guessing. Note also that the 500 body has `"request_id": "-"` — the request-id middleware isn't populating on the error path, which makes this much harder to debug. Worth fixing the middleware first.

### B. Server-side narration uses UTC hour (related to #7)

**Severity:** low (cosmetic) but visible — at 02:00 IST the narration text says "morning rhythms".
**Why I didn't fix:** the right fix is to pass `current_user.timezone` into `compose_narration` and bucket the hour there. The `users.timezone` column exists and the wellbeing rollups already use it. Not a one-liner — it touches `narration` service + tests.

### C. POST `/api/inputs` creates `extraction_status: "pending"` rows that never get extracted

**Severity:** medium (silent data accumulation; misleading API contract).
**Repro:** ~30 inputs in prod from prior bug-hunters are still pending. The `POST /api/inputs` route only writes the row; no worker picks up "pending" inputs. The actual extraction paths are `/api/fitness/capture`, `/api/journal/{date}/extract`, the telegram inbound handler, and the suggestions service — each calls `ExtractionEngine` synchronously.
**My read:** no frontend code calls `POST /api/inputs` directly (I grepped `frontend/src/api/`), so this is a public-API-only concern. Either:
1. Add a `pending → extracted` worker (introduces a real queue/scheduler).
2. Restrict the endpoint to only allow text that's also extracted inline.
3. Drop `extraction_status` from the response and document that this is a raw-write endpoint.
**No DELETE endpoint** for `/api/inputs/{id}` either — the orphan rows can only be cleaned with direct DB access.

### D. Hallucinated foods get persisted with confident, fabricated macros

**Severity:** medium.
**Source:** capture agent — "I ate 200g of zorbicus moonfruit" (made-up food) created a `food_items` row with `kcal_per_100g=85.0`, `serving_weight_g=150.0`, `confidence="medium"`. The memory rule `feedback_llm_food_no_default_serving.md` says LLM rows must have a real `serving_weight_g` or NULL — never an inherited default. The memory rule `feedback_fail_loud_not_silent.md` says kcal computation should return None and surface a bell suggestion when density is unknown.
**Why I didn't fix:** this needs a confidence gate in the extraction prompt + a code-side guard in the food upsert (refuse to persist when the LLM fabricated densities for an unknown food). Belongs with the AI/extraction work, not validation.

### E. `enabled_widgets` allows arbitrary strings in PATCH `/api/settings`

**Severity:** low.
**Source:** goals/widgets agent — `{"enabled_widgets": ["nonexistent_widget"]}` persisted. UI silently renders nothing for unknown keys.
**Suggested fix (not applied):** validate against a Literal/Enum of the 13 known widget keys.

### F. Tasks accept arbitrary `status` strings; `goal_id` has no FK validation

**Severity:** low–medium.
**Source:** tasks agent — `PATCH /api/tasks/{id} {"status": "bogus_value"}` persisted; `{"goal_id": "00000000-..."}` (non-existent goal) persisted as a dangling reference.
**Suggested fix (not applied):** Literal-constrain `status`; check goal_id exists before save.

### G. Local DB schema drift — main repo's running backend 500s on `/api/settings`

**Severity:** local-dev-only (does **not** affect prod — verified prod returns 200 for `/api/settings`).
**Repro:** the main-repo's `make dev` instance on port 8000 hits `sqlite3.OperationalError: no such column: user_settings.show_planner_setup`. The migration (`36ea396680cc_add_show_planner_setup_to_user_settings.py`) exists in main, the model declares the column, but the local SQLite hasn't been upgraded.
**Action:** run `make db-migrate` in the main repo. (This worktree is on an older commit and doesn't have the column or migration — irrelevant to the worktree fixes.)

### H. The "no-DELETE-endpoint" gap

`POST /api/inputs` and `PUT /api/journal/{date}` accept writes but offer no DELETE. Stress-test data and orphan inputs accumulate forever. Worth adding for testability even if not for users — the prod test user currently has dozens of stuck `pending` inputs and journal rows from the agents I ran today that I couldn't clean up via the API.

---

## Things I noticed but punted on

These felt like UX-debate material rather than bugs. Listing for visibility:

- **Goal POST silently drops unknown fields**: `{"name":"x","status":"banana"}` → 200, `status` ignored. PATCH-status correctly 422s. Inconsistent.
- **`meal_type` is unconstrained** — `"second-breakfast-elevenses"` persists. Likely should be Literal-bound.
- **`/api/fitness/foods/search?q=…` returns broad results for nonsense** (`q=';"<>` returned oat milk + paneer tikka). Looks like alias-strip ranking; not a SQLi, just noisy.
- **Journal/dates with inverted range silently returns empty array**, while wellbeing summary correctly 400s the same shape. Inconsistent.
- **`request_id: "-"` in 500 bodies** — the middleware isn't populating on the error path. Hurts observability everywhere.
- **Font preload warning** for `Fraunces.woff2` — preload + not-used-soon. Minor perf nit.
- **Greeting flicker on slow connections** would still show fallback greeting → real greeting; that's expected — the fix is just that the fallback is no longer wrong.
- **Tasks page on prod has 7 leftover BUGTEST tasks + 4 leftover BugTest goals** from this hunt. Per the "leave evidence" approach I left them visible for you. Easy to clean up via the API once you're happy with the report.

---

## Verification matrix

| Fix | Local repro confirmed | Local fix confirmed | Test suite |
|---|---|---|---|
| Task priority bounds | yes | 422 on -3 / 99 / 0; 200 on 4 | backend tests pass |
| Task title min/max | yes | 422 on empty | backend tests pass |
| Goal name min/max | yes | 422 on 500-char | backend tests pass |
| Nutrition macros ge=0 | yes | 422 on -500 kcal; 200 on 300 | backend tests pass |
| UTC → local date | yes (prod fitness fetched May 25 at 02:03 IST) | dev frontend at 02:21 IST fetched 2026-05-26 | frontend tests pass |
| Weekly-summary URL | yes (prod 404 in console) | grep confirms only `/weekly-summary` remains | frontend tests pass |
| Today greeting | yes (prod at 02:03 said "Good evening.") | local at 02:21 → "Late night, friend." (screenshot in `docs/bug-hunt/screenshots/local-today-after-fix.png`) | frontend tests pass |
| UI long-name overflow | (mitigated by length caps) | n/a | n/a |

690 backend tests pass. 257 frontend tests pass. `make lint` clean.

---

## Production verification status

**Not yet deployed.** All fixes verified against a worktree backend running locally (port 8765) against the shared dev DB. The fixes are pure validation + URL/copy changes — they are safe to deploy without a migration. Recommend:

```
make deploy        # CI deploys
# then re-run the API agents in §Fixed-in-this-branch to confirm 422s come back
```

If you want me to deploy and re-verify, I can — I held off because deploys are user-visible side effects.

---

## Files changed

```
backend/app/domains/tasks/schemas.py             priority + title bounds
backend/app/domains/goals/schemas.py             name min/max
backend/app/domains/nutrition/schemas.py         macros ge=0
frontend/src/lib/dates.ts                        + todayLocalIso()
frontend/src/api/weekly-summary.ts               URL typo
frontend/src/pages/Today.tsx                     time-of-day fallback greeting
frontend/src/pages/Fitness.tsx                   UTC → local date
frontend/src/pages/Journal.tsx                   UTC → local date
frontend/src/hooks/useJournal.ts                 UTC → local date
frontend/src/components/DateStrip.tsx            UTC → local date
frontend/src/components/DayMealsList.tsx         UTC → local date
frontend/src/components/BoardCard.tsx            UTC → local date
frontend/src/components/MealDatePicker.tsx       UTC → local date
frontend/src/components/TaskBoard.tsx            UTC → local date
frontend/src/widgets/CheatBudget.tsx             UTC → local date
frontend/src/widgets/JarvisNotices.tsx           UTC → local date

docs/bug-hunt/BUG-REPORT.md                      this file
docs/bug-hunt/screenshots/                       prod walkthrough + after-fix
```
