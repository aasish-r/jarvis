# Settings domain

Owns per-user preferences — push level, enabled Widgets, planner setup. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `UserSettings`.
- `schemas.py` — `UserSettingsResponse`, `UserSettingsUpdate` (partial update).
- `service.py` — `get_or_create`, `update_settings`, `get_push_level`, `may_initiate`.
- `push.py` — push-level semantics: `Initiation`, `PUSH_LEVELS`, `semantics`, `allows_initiation`, `directness_guide`. Pure (no DB imports) so copy prompts can use it.
- `router.py` — HTTP surface mounted at `/api/settings`.

## Model and invariants

- Exactly one `UserSettings` row per user (`user_id` unique); `get_or_create` lazily creates it with defaults.
- `push_level` defaults to `3` and the update schema constrains it to `1..5`.
- `enabled_widgets` defaults to `["yesterday", "open_loops", "body_today", "week_question"]`.
- `rail_collapsed_by_page` defaults to `{}`; it is legacy state from the deleted Companion Rail (ADR-0017) and is retained but no longer read by any surface. `show_planner_setup` defaults to `True`.

## Push level (1–5)

Push level is **global** (one row per user; per-domain levels are deferred). It is how hard the coach pushes — not how many messages it sends (Ruling 16, #170). One intensity sets three things together: frequency of unprompted initiation, directness (observation → question → challenge), and whether it proposes plan changes unprompted.

| Level | Name | Initiation frequency | Directness | Proposes plan changes unprompted |
| --- | --- | --- | --- | --- |
| 1 | Witness | Never initiates unprompted; speaks only on surfaces the user opens | Observation only; no question, no challenge | Never |
| 2 | Gentle | At most once a week — the weekly reflection-ready bell item | Observation → soft question | Never |
| 3 | Balanced (default) | Daily at most — weekly reflection + evening day-ahead prompt | Observation → direct question | Never |
| 4 | Direct | A few times a week — adds goal nudges when a goal is slipping or inactive | Question first; challenges a slipped commitment using the user's own words | Never |
| 5 | Rigorous | Whenever there is something worth saying | Challenge: names the gap between what mattered and what happened | May |

`push.py` owns the table — the README and the code must stay in sync.

### Where it gates

Proactive producers call `service.may_initiate(db, user_id, initiation)`; it reads the live global setting, so changing it changes subsequent behaviour. One contact class per existing proactive path:

| Path | `Initiation` | Minimum level |
| --- | --- | --- |
| `notifications.service.create_weekly_ready` (weekly "reflection is ready" bell item) | `REFLECTION` | 2 |
| `notifications.service.create_next_day_plan_ready` (evening "Plan tomorrow" bell item) | `DAY_AHEAD` | 3 |
| `suggestions.service.generate_goal_nudges` (`goal_nudge` suggestions) | `GOAL_NUDGE` | 4 |
| Future unprompted plan-change proposals (no producer yet; #176/#182) | `PLAN_CHANGE` | 5 |

Suppressed producers write nothing and return `None` / `[]`.

Not gated, because they are user-configured reminders or user-initiated surfaces rather than coach agenda:
- task reminders (`task_reminder`, `task_due`) and planner reminders (`slot_lead`, `slot_start`, `focus_checkin`);
- reflection **generation** — the Journal is a user-opened surface; the copy follows the directness ladder, but a level-1 user still gets the reflection they opened;
- suggestions extracted from the user's own journal or capture.

Queued bell items created before a level drop are not retracted; only new contact is suppressed. Delivery tiers, caps and decay are #177; digest inclusion is #186 (wave 3, deferred) and must consult this same seam when it lands.

### Directness

Every coach copy prompt (daily/weekly/monthly reflection, weekly summary, Today narration, goal nudge) embeds `directness_guide(level)`. Level 1 is observation only; level 5 is a challenge. Warmth is never traded away — `WITNESS_FRAMING` still applies at every level.

## Endpoints (`/api/settings`)

- `GET ""` — current settings (creates a defaults row if none).
- `PATCH ""` — partial update from `exclude_unset` fields; emits the `settings` Effect.

## Behavior and gotchas

- Every `update_settings` write declares the `settings` Effect through `write_effect` (ADR-0007).
- `get_push_level` / `may_initiate` create the defaults row on first read, like every other settings read.

## Frontend

- `frontend/src/pages/Settings.tsx`, `frontend/src/hooks/useSettings.ts`, `frontend/src/api/settings.ts`, `frontend/src/types/settings.ts`.
- There is no push-level control in the Settings UI yet; the value is editable through the `settings.update` capability and `PATCH /api/settings`.

## Tests

- Backend: `backend/tests/domains/test_settings.py`, `backend/tests/test_settings_capabilities.py`, `backend/tests/test_push_level.py` (semantics + gating of notifications, suggestions and reflections).
