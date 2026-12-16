# Mental domain

Owns the focus system: the Focus page's read models (the day dashboard/overview with the focus trend behind Progress, and the week/month read of #557), the focus pause record, and the plan-vs-reality overlay for planner focus blocks. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `FocusPause` (one pause shown while a focus block was running).
- `schemas.py` — focus dashboard/overview/trend models; the #557 contracts: the focus week (`FocusWeekResponse` and its parts), the target accept, and the device-token pause context and record.
- `service.py` — focus summary/dashboard/overview, focus trend (`compute_trend`, batched, `compute_follow_through`), the Memory-rule focus target (`parse_daily_focus_target`, `focus_rules`, `focus_target_on`, `list_focus_rule_evidence`).
- `focus_week.py` — the Focus page's week/month read (`get_focus_week`) and the target offer accept (`accept_target`); `period_bounds`. See *Focus week read model*.
- `pause.py` — the pause on the server: `pause_context` / `build_pause_context(db, user_id, now)`, `record_pause`, `theme_summary` (delegates to `pause_themes`).
- `pause_themes.py` — `read_theme_summary` (counts, themes, ideas), `recent_theme_labels`, and `consolidate_user_themes` / `users_with_themes` for the daily job.
- `app/ai/focus_pause.py` (outside the domain) — the reply composer `compose_pause_reply` and the label consolidation `consolidate_theme_labels`, both through `LLMTask`/`Prompt` with a deterministic audit. It imports no domain and holds the coaching `Reason` values as plain text (`PAUSE_REASONS`); a test pins them to `coaching.reasons.REASONS`.
- `app/ai/capabilities/focus.py` — the Assistant's `focus.week` read over `get_focus_week` plus coaching's change and "Next to try". See *Assistant*.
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
- `GET /focus-day?date=` — one local day for the Focus Day view, any day (default today): focused minutes against the target, blocks, opens during focus, outside minutes, the day's blocks and marks (a running block has status `in_progress` and no action; Finish is the top bar's), and the day's pauses with the owner's answers (`FocusDayResponse`).
- `GET /focus-week?start=&period=week|month` — everything the Focus page draws (figures with the previous-period change, day columns, per-app in-focus and outside tables, the target strip and offer, focus lessons, the "why" themes).
- `POST /target/accept` — accept the offered 15-minute raise or step-down; edits the Memory rule (declares `memory` and `mental`). 409 when the request no longer matches the offer.
- Device-token: `GET /pause/context` (the running focus window, today's windows, this week's change, up to 3 shortcuts, tracked items with whether they pause) and `POST /pause` (record the outcome; the reply and theme for an answer; declares `mental`).

## Focus week read model (#557)

`focus_week.get_focus_week(db, user_id, start, period)` is one fixed set of queries (blocks with check-ins, wellbeing events, active memories, lesson provenance, pause themes) however long the period; a month costs what a week does. `compute_trend` (the overview's Progress) reads through the same `load_focus_facts` batch instead of one query set per day.

- **Counted focus blocks.** A focus `TimeBlock` counts when it has begun and was not dropped (`cancelled`); a running session counts until now. A deleted block (ADR-0064) is not read at all: `load_focus_facts` excludes it, so it is neither counted nor listed. Focused minutes are planned minutes minus the block's in-block tracked time. A day's *planned* minutes count every block not dropped, including ones later in the day or week; focused minutes and distraction count only blocks that have begun. Dropped blocks and attention outside every counted block are neutral. A site or app marked as work (category `professional`) never pauses and is never distraction: its time inside a block is focused time and its opens there count nowhere; its time outside focus is still shown, neutrally, in "where your time went".
- **Distraction vs outside.** An attention session (wellbeing's `group_sessions` / `session_seconds` seam) is split against the merged counted windows: seconds inside are distraction minutes, an open that starts inside is a distraction open; the rest is outside minutes and opens. Outside use is only ever exposed as `outside_*` fields and the `outside_apps` table. App and site labels are canonical (YouTube web + app are one row).
- **Previous period, same days.** Mon–Thu against Mon–Thu while a week runs; day 1–N against day 1–N for a month (clamped to the previous month's length). A finished period compares with the same number of days. `previous_start`/`previous_end` are the whole previous period (for the arrows).
- **Figures.** Focused minutes, days the target was hit (of the days that had a target; the day's target is the highest active Planning/Everywhere rule that applies that weekday), in-focus opens, follow-through as done and dropped counts of focus blocks (never a rate), and the average check-in focus rating (`None` with no check-ins).
- **Day detail.** (`detail` of `focus-day`.) Each block row has its local times, focused of planned minutes, opens, the breaker app (most in-block minutes), the first-slip minute (minutes from block start to the first in-block open), and its check-in. The ribbon marks are every open today, in focus or neutral outside.
- **Target offer.** The rule is the active Planning/Everywhere rule with the highest stated target. Over the last five weekdays *before today* (today is unfinished): hit on 4 → raise 15 min; missed on 4 → step down 15 min (never to zero, never past 24 h); otherwise none. Weekdays the rule's schedule skips count as neither, and so do days on or before the rule was last set (its `updated_at`, local date): an accepted raise is earned afresh, never judged against days that ran under the old target. `POST /target/accept` re-computes the offer and only edits when `direction` and `to_minutes` match it (`ValueError` → 409), rewriting the amount in the rule's text through `memory.update_memory` and keeping the owner's style (`2 hours` → `3 hours`, `2h` → `135m` when not a whole hour). A read never edits the rule.
- **Lessons.** Active Memory lessons in the Planning group that mention focus or whose provenance is a focus block's check-in (`session_feedback`), newest first, with where they were saved.
- **Pauses.** The "why" card is `pause.theme_summary`. A pause whose `time_block_id` points at a deleted block is unattributed, never an error.

## The pause (#557)

**Windows.**
- A planned focus block (`block_type="focus"`, `status="planned"`) pauses from its `starts_at` to its `ends_at`. A block ticked done or dropped stops pausing, and meetings never pause.
- A focus session (`in_progress`) pauses until it is finished. Its `ends_at` in the context is its planned end while that is ahead (a session started with a length, #577), else a rolling end 60 minutes ahead (`SESSION_HORIZON_MINUTES`), so it stays `running` past its planned length until Finish; `minutes_left` is always `null`; devices refresh on their own cadence. The phone header chip shows `running` only when its `source` is `session` (the one block Finish ends).
- When a session and a planned block overlap, the session counts as running. When planned blocks overlap, the one that started latest counts.
- `windows` lists today's focus windows that haven't ended (the session first, then planned blocks in start order) so a device can decide offline. With nothing running, `running` is `null` and devices show nothing.

**Context.**
- *This week's change* is the `behaviour` on `coach_behaviour_contracts` whose `week_start` is the Monday before this week (a contract's week is the reviewed week; its behaviour runs the following week), read with a plain `sqlalchemy.table()` read so mental never imports coaching.
- *Shortcuts* are the owner's 3 most-used theme labels from answers in the last 14 days, ties broken by most recent, verbatim.
- *Tracked items* are enabled items only; `pauses` is `pause_enabled and category != "professional"`.

**Recording.**
- Every outcome writes one `FocusPause`. The server works out the interrupted block from what was running at `occurred_at` (a future `occurred_at` is clamped to now). If nothing was running it uses the device's `time_block_id`, but only when that block still exists, is the owner's focus block and was not deleted (ADR-0064); otherwise the pause is unattributed: no block is invented, and no call fails on a deleted block.
- *Typed answer:* one model call (`settings.simple_model`, 8 s timeout) with the answer, block title, the block's open tasks, the opened app's label and up to 30 recent theme labels. It returns a headline and one-sentence body; a theme (the exact existing label when it matches ignoring case, spacing and end punctuation, otherwise a new label cleaned to at most 60 chars); a reason, dropped unless it is one of the closed values; and `split_task`, only for a task really attached to the block.
- *Model fails or times out:* no reply, the record is still written and the device still gets `open_minutes: 5`. The answer joins an exactly matching label, or a short answer (≤ 40 chars) becomes its own label for the job to tidy.
- *Shortcut tap:* joins that theme with no model call; `answer` is the label and `reason` is inherited from the theme's latest reasoned answer.

**Themes.**
- `theme_summary` counts every outcome (`total`/`back`/`skip`/`answered`) in the period's local days. Below 10 answers `themes` is empty.
- At 10 or more answers themes are ordered by count, each with a verbatim `example_quote` (the latest typed answer rather than a shortcut label) and its most common `reason`.
- The top 3 themes with at least 2 answers carry one idea: `mark_as_work` (with `tracked_item_id`) when the answers say the app was needed for work and most hit one tracked item that isn't already work; `make_change` for `unclear`/`too-hard`, `capacity`, or `no-cue`/`avoidance`; `ask_jarvis` otherwise.
- **Consolidation job** `focus_pause_themes`, daily 03:40 UTC in `core/scheduler.py`, one session and commit per owner: first an exact merge (case, spacing, punctuation) into the most-used spelling with no model; then, only when a themed answer arrived in the last 26 h, one model call over up to 60 labels from the last 90 days. A merge may keep only one of the owner's own labels; invented labels are dropped by the audit, and absorbed labels are rewritten on every row of that owner. A model failure keeps the exact merges.

## Assistant (#557)

`focus.week` (visible, read, not core; `period` week or month, `when` this or last) answers "how was my focus this week?" in prose, with no View Component, from `get_focus_week`, the same read as the page: focused time against the daily target, distraction during focus with its top app, the top pause theme and the change since last period. For the current week it adds coaching's change (`focus_change`) and the "Next to try" pattern (`focus_next`). `coverage.py` lists mental as covered and read-only: it has no Assistant write, and it serves no `/api/mental/focus-habits`, seeds no habits and ticks nothing from a journal read.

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

- `frontend/src/pages/Focus.tsx` (route `/focus`, under Reflect in the top nav beside Journal; `/mental-health` redirects there keeping the query) with its cards in `components/focus/`, `api/mental.ts` (`getFocusWeek`, `acceptFocusTarget`), `types/mental.ts` (the #557 contract types).

## Tests

- `backend/tests/domains/test_mental.py` (focus habits gone, focus dashboard/overview; the dashboard test pins block-only minutes and no `quality_score`), `test_focus_contracts.py` (the migration up and down, the wipe deleting pauses, `pause_enabled`, the auth planes, the published shapes, the import boundaries), `test_focus_pause.py` (context, recording, re-resolution, a deleted block, themes and ideas, consolidation and the job), `test_focus_pause_composer.py` (the prompt, parsing and audit, the reason vocabulary), `backend/tests/test_capabilities_focus.py` (`focus.week`), `test_focus_week.py` (the week/month read, figures, neutral outside use, best hours, today, the target offer and accept, lessons, query count), `test_focus_trend.py` (batched trend), `test_reality_overlay.py`.
