# Mental domain

Owns the focus system: the Focus page's read models (the day dashboard/overview with the focus trend behind Progress, and the week/month read of #557), the focus pause record, and the plan-vs-reality overlay for planner focus blocks. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `FocusPause` (one pause shown while a focus block was running).
- `schemas.py` — focus dashboard/overview/trend models; the #557 contracts: the focus week (`FocusWeekResponse` and its parts), the target accept, and the device-token pause context and record.
- `service.py` — focus summary/dashboard/overview, focus trend (`compute_trend`, `compute_follow_through`), the Memory-rule focus target (`parse_daily_focus_target`, `list_focus_rule_evidence`).
- `focus_week.py` — the Focus page's week/month read (`get_focus_week`) and the target offer accept (`accept_target`); `period_bounds`. **Stubs until #557 T2** (routes answer 501).
- `pause.py` — the pause on the server: `pause_context`, `record_pause`, `theme_summary` (themes and pause counts for the page). **Stubs until #557 T3** (routes answer 501).
- `reality_overlay.py` — per-block opens and lost-time overlay for planner focus blocks. Reads wellbeing's public `sessions` seam (`group_sessions`, `session_seconds`) instead of importing rollup internals.
- `router.py` — HTTP surface, mounted at `/api/mental`.

## Vocabulary

- **Distraction** is tracked-app use *during a focus block* (its planned window, or a focus session the owner started) and nothing else. Tracked use outside every focus block is "where your time went": neutral minutes and opens, never called distraction, with no prompt or idea attached.
- **The pause** is the in-focus interruption that asks "What pulled you here?" on the phone or in Chrome. It never blocks: every choice lets the app open, and an answer opens it for 5 minutes without pausing again.

## Model and invariants

- `FocusPause`: who (`user_id`), which device (`device_id`, FK `wellbeing_devices` `ON DELETE CASCADE`), when (`occurred_at`, UTC), `platform` (`android` | `web`) with `app_package` or `domain`, the interrupted block (`time_block_id`, FK `time_blocks` `ON DELETE SET NULL`; SQLite does not enforce it and the planner deletes blocks with `db.delete`, so readers treat a pause whose block no longer exists as unattributed), `outcome` (`back` | `skip` | `answered`), the `answer` text, its `theme` label in the owner's words, an optional coaching `reason` value, and the reply shown (`reply_headline`, `reply_body`). Every outcome is recorded, so "Back to work" can be counted.
- `reality_overlay` marks an open "big" at ≥5 minutes (300 s).

## Decisions (#557)

- **Pause storage.** App opens reach the server in 15-minute batches, so a pause answer cannot live on its open event. It is its own small mental-owned row, written by the device-token `POST /pause` at the moment of the pause.
- **Wipe path.** The wellbeing wipe (`POST /api/wellbeing/wipe`) must delete pauses, and wellbeing must not import mental. A pause hangs off its device; the wipe deletes devices through core's `delete_with_dependents` (ADR-0025), which deletes every row that FKs the device first. The FK also says `ON DELETE CASCADE` for databases that enforce it (SQLite here does not).
- **Theme storage.** Themes are not a table: a theme is the distinct `theme` label on pause rows, kept in the owner's phrasing. Consolidating near-duplicates rewrites those labels (T3's scheduled job). Counts and an example quote are read from the rows.
- **Reason without coaching.** Mental never imports coaching, so `reason` is plain text holding a coaching `Reason` value. Coaching reads mental (its `/api/coaching/focus/*` endpoints), never the other way round; mental reads coaching's behaviour-contract row only through a plain DB read where the pause needs this week's change text.
- **Work items never pause.** "Mark as work" is the tracked item's category `professional`; with `pause_enabled` (wellbeing, default true) it decides whether an item pauses. No new column.

## Endpoints (`/api/mental`)

- `GET /focus-dashboard?date=`, `GET /focus-overview?date=&weeks=` — the current day read models. `focus-overview` carries `progress` (the focus trend over the `weeks` window); its follow-through is done and dropped counts.
- `GET /focus-week?start=&period=week|month` — everything the Focus page draws (figures with the previous-period change, day columns, per-app in-focus and outside tables, best hours, today's detail, the target strip and offer, focus lessons, the "why" themes). 501 until T2.
- `POST /target/accept` — accept the offered 15-minute raise or step-down; edits the Memory rule (declares `memory` and `mental`). 409 when the request no longer matches the offer. 501 until T2.
- Device-token: `GET /pause/context` (the running focus window, today's windows, this week's change, up to 3 shortcuts, tracked items with whether they pause) and `POST /pause` (record the outcome; the reply and theme for an answer; declares `mental`). 501 until T3.

## Behavior and gotchas

- **Focus habits were removed (#557).** `MentalFocusHabit` / `MentalFocusHabitCompletion`, the `/focus-habits` endpoints, default seeding (Phone away, 10m meditation, Site blocker on), `complete_focus_habits_from_journal` and its call in the journal reader are gone; a journal read ticks nothing. Migration `2026_12_04_focus_coaching` dropped both tables with their data (no export, owner-approved). The glossary's **Habit** is the goal-linked recurring task; "focus habits" were a second meaning of the same word.
- **Mood logging was removed (#550).** `MentalFitnessLog` (mood / meditation / focus *session* logs), its `/logs` CRUD, the `mental.log_session` / `mental.delete_log` Capabilities, journal extraction of `mood`/`mental` items and the `mood`/`mental` suggestion materializers are gone; migration `2026_12_01_drop_mental_fitness_logs` dropped the table and its data (no export).
- Focus summaries read across planner (`TimeBlock` focus blocks only, `SessionFeedback`), wellbeing, and rule memories (`parse_daily_focus_target` over active memories of kind `rule` that apply that weekday; a rule with no schedule weekdays applies every day). The overview's `rules` list is the same rule evidence.
- Focus minutes (`today_focus_minutes`, the dashboard's `actual_focus_minutes`) come from focus blocks alone: planned minutes minus in-block distraction. There are no manual focus-session minutes and no mood-derived `quality_score` on the dashboard stats. `focus_quality` / `work_quality` on the trend are session-feedback ratings.
- Wellbeing read models canonicalize source labels (YouTube web + Android into one "YouTube" bucket, Android packages into app names).
- The reality overlay deliberately keeps **raw** labels (`instagram.com`, `com.instagram.android`) even though the boundaries come from the same wellbeing sessions seam. Unifying those labels is a product decision, not part of the seam.
- The old focus-coach surface (the "Coaching" section, `GET /focus-coach`, LLM-composed suggestions) was retired; only the focus trend that powers Progress remains.
- `planner/compute_day.py` calls `get_reality_overlay` to attach reality data to focus blocks.

## Frontend

- `frontend/src/pages/MentalHealth.tsx` (route `/focus`, its own top-nav entry next to Planner since #555; `/mental-health` redirects there keeping the query), `api/mental.ts` (`getFocusWeek`, `acceptFocusTarget` beside the day reads), `types/mental.ts` (the #557 contract types), `components/MentalFocusDashboard.tsx` (no habit section; follow-through reads done and dropped), `hooks/useMentalFocusDashboard.ts`.

## Tests

- `backend/tests/domains/test_mental.py` (focus habits gone, focus dashboard/overview; the dashboard test pins block-only minutes and no `quality_score`), `test_focus_contracts.py` (the migration up and down, the wipe deleting pauses, `pause_enabled`, the 501 stubs and their auth planes, the published shapes, the import boundaries), `test_focus_trend.py`, `test_reality_overlay.py`.
