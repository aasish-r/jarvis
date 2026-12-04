# Mental domain

Owns the focus system: the Focus page's read models (the day dashboard/overview with the focus trend behind Progress, and the week/month read of #557), the focus pause record, and the plan-vs-reality overlay for planner focus blocks. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `FocusPause` (one pause shown while a focus block was running).
- `schemas.py` — focus dashboard/overview/trend models; the #557 contracts: the focus week (`FocusWeekResponse` and its parts), the target accept, and the device-token pause context and record.
- `service.py` — focus summary/dashboard/overview, focus trend (`compute_trend`, batched, `compute_follow_through`), the Memory-rule focus target (`parse_daily_focus_target`, `focus_rules`, `focus_target_on`, `list_focus_rule_evidence`).
- `focus_week.py` — the Focus page's week/month read (`get_focus_week`) and the target offer accept (`accept_target`); `period_bounds`. See *Focus week read model*.
- `pause.py` — the pause on the server: `pause_context`, `record_pause`, `theme_summary` (themes and pause counts for the page). **Stubs until #557 T3** (routes answer 501).
- `reality_overlay.py` — per-block opens and lost-time overlay for planner focus blocks, and `load_focus_facts`, the batched read (focus blocks with check-ins, attention sessions classified in or outside focus) behind the focus week and the trend. Reads wellbeing's public `sessions` seam (`group_sessions`, `session_seconds`) instead of importing rollup internals.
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
- `GET /focus-week?start=&period=week|month` — everything the Focus page draws (figures with the previous-period change, day columns, per-app in-focus and outside tables, best hours, today's detail, the target strip and offer, focus lessons, the "why" themes).
- `POST /target/accept` — accept the offered 15-minute raise or step-down; edits the Memory rule (declares `memory` and `mental`). 409 when the request no longer matches the offer.
- Device-token: `GET /pause/context` (the running focus window, today's windows, this week's change, up to 3 shortcuts, tracked items with whether they pause) and `POST /pause` (record the outcome; the reply and theme for an answer; declares `mental`). 501 until T3.

## Focus week read model (#557)

`focus_week.get_focus_week(db, user_id, start, period)` is one fixed set of queries (blocks with check-ins, wellbeing events, active memories, lesson provenance, pause themes) however long the period; a month costs what a week does. `compute_trend` (the overview's Progress) reads through the same `load_focus_facts` batch instead of one query set per day.

- **Counted focus blocks.** A focus `TimeBlock` counts when it has begun and was not dropped (`cancelled`); a running session counts until now. Focused minutes are planned minutes minus the block's in-block tracked time. A day's *planned* minutes count every block not dropped, including ones later in the day or week; focused minutes and distraction count only blocks that have begun. Dropped blocks and attention outside every counted block are neutral. A site or app marked as work (category `professional`) never pauses and is never distraction: its time inside a block is focused time and its opens there count nowhere; its time outside focus is still shown, neutrally, in "where your time went".
- **Distraction vs outside.** An attention session (wellbeing's `group_sessions` / `session_seconds` seam) is split against the merged counted windows: seconds inside are distraction minutes, an open that starts inside is a distraction open; the rest is outside minutes and opens. Outside use is only ever exposed as `outside_*` fields and the `outside_apps` table. App and site labels are canonical (YouTube web + app are one row).
- **Previous period, same days.** Mon–Thu against Mon–Thu while a week runs; day 1–N against day 1–N for a month (clamped to the previous month's length). A finished period compares with the same number of days. `previous_start`/`previous_end` are the whole previous period (for the arrows).
- **Figures.** Focused minutes, days the target was hit (of the days that had a target; the day's target is the highest active Planning/Everywhere rule that applies that weekday), in-focus opens, follow-through as done and dropped counts of focus blocks (never a rate), and the average check-in focus rating (`None` with no check-ins).
- **Today.** Each block row has its local times, focused of planned minutes, opens, the breaker app (most in-block minutes), the first-slip minute (minutes from block start to the first in-block open), and its check-in. The ribbon marks are every open today, in focus or neutral outside.
- **Best hours.** Focused seconds by weekday × local hour across the selected period (block time minus in-block slips, cut at local hour boundaries); only non-empty cells are listed.
- **Target offer.** The rule is the active Planning/Everywhere rule with the highest stated target. Over the last five weekdays *before today* (today is unfinished): hit on 4 → raise 15 min; missed on 4 → step down 15 min (never to zero, never past 24 h); otherwise none. Weekdays the rule's schedule skips count as neither, and so do days on or before the rule was last set (its `updated_at`, local date): an accepted raise is earned afresh, never judged against days that ran under the old target. `POST /target/accept` re-computes the offer and only edits when `direction` and `to_minutes` match it (`ValueError` → 409), rewriting the amount in the rule's text through `memory.update_memory` and keeping the owner's style (`2 hours` → `3 hours`, `2h` → `135m` when not a whole hour). A read never edits the rule.
- **Lessons.** Active Memory lessons in the Planning group that mention focus or whose provenance is a focus block's check-in (`session_feedback`), newest first, with where they were saved.
- **Pauses.** The "why" card is `pause.theme_summary` (T3); until it lands the page shows it empty. A pause whose `time_block_id` points at a deleted block is unattributed, never an error.

## Behavior and gotchas

- **Focus habits were removed (#557).** `MentalFocusHabit` / `MentalFocusHabitCompletion`, the `/focus-habits` endpoints, default seeding (Phone away, 10m meditation, Site blocker on), `complete_focus_habits_from_journal` and its call in the journal reader are gone; a journal read ticks nothing. Migration `2026_12_04_focus_coaching` dropped both tables with their data (no export, owner-approved). The glossary's **Habit** is the goal-linked recurring task; "focus habits" were a second meaning of the same word.
- **Mood logging was removed (#550).** `MentalFitnessLog` (mood / meditation / focus *session* logs), its `/logs` CRUD, the `mental.log_session` / `mental.delete_log` Capabilities, journal extraction of `mood`/`mental` items and the `mood`/`mental` suggestion materializers are gone; migration `2026_12_01_drop_mental_fitness_logs` dropped the table and its data (no export).
- Focus summaries read across planner (`TimeBlock` focus blocks only, `SessionFeedback`), wellbeing, and rule memories (`parse_daily_focus_target` over active memories of kind `rule` that apply that weekday; a rule with no schedule weekdays applies every day). The overview's `rules` list is the same rule evidence.
- Focus minutes (`today_focus_minutes`, the dashboard's `actual_focus_minutes`) come from focus blocks alone: planned minutes minus in-block distraction. There are no manual focus-session minutes and no mood-derived `quality_score` on the dashboard stats. `focus_quality` / `work_quality` on the trend are session-feedback ratings.
- Wellbeing read models canonicalize source labels (YouTube web + Android into one "YouTube" bucket, Android packages into app names).
- The reality overlay deliberately keeps **raw** labels (`instagram.com`, `com.instagram.android`) even though the boundaries come from the same wellbeing sessions seam. Unifying those labels is a product decision, not part of the seam.
- The focus trend's `opens` is opens *inside focus blocks* (it used to fall back to the day's opens when a day had no block opens); `day_distraction_minutes` is the day's whole tracked time and is reported beside distraction, not as it.
- The old focus-coach surface (the "Coaching" section, `GET /focus-coach`, LLM-composed suggestions) was retired; only the focus trend that powers Progress remains.
- `planner/compute_day.py` calls `get_reality_overlay` to attach reality data to focus blocks.

## Frontend

- `frontend/src/pages/MentalHealth.tsx` (route `/focus`, its own top-nav entry next to Planner since #555; `/mental-health` redirects there keeping the query), `api/mental.ts` (`getFocusWeek`, `acceptFocusTarget` beside the day reads), `types/mental.ts` (the #557 contract types), `components/MentalFocusDashboard.tsx` (no habit section; follow-through reads done and dropped), `hooks/useMentalFocusDashboard.ts`.

## Tests

- `backend/tests/domains/test_mental.py` (focus habits gone, focus dashboard/overview; the dashboard test pins block-only minutes and no `quality_score`), `test_focus_contracts.py` (the migration up and down, the wipe deleting pauses, `pause_enabled`, the auth planes, the published shapes, the import boundaries), `test_focus_week.py` (the week/month read, figures, neutral outside use, best hours, today, the target offer and accept, lessons, query count), `test_focus_trend.py` (batched trend), `test_reality_overlay.py`.
