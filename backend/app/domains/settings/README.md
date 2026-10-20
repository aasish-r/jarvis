# Settings domain

Owns per-user preferences — push level, coach consent, enabled Widgets, planner setup. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `UserSettings`.
- `schemas.py` — `UserSettingsResponse`, `UserSettingsUpdate` (partial update), `CoachSources`, `CoachSourcesUpdate`.
- `service.py` — `get_or_create`, `update_settings`, `get_push_level`, `may_initiate`, `get_coach_sources`, `may_read`.
- `push.py` — push-level semantics: `Initiation`, `PUSH_LEVELS`, `semantics`, `allows_initiation`, `directness_guide`. Pure (no DB imports) so copy prompts can use it.
- `consent.py` — coach-consent semantics: `ConsentFamily`, `CONSENT_FAMILIES`, `DEFAULT_COACH_SOURCES`, `normalize_coach_sources`, `allows_read`, `enabled_families`. Pure.
- `router.py` — HTTP surface mounted at `/api/settings`.

## Model and invariants

- Exactly one `UserSettings` row per user (`user_id` unique); `get_or_create` lazily creates it with defaults.
- `push_level` defaults to `3` and the update schema constrains it to `1..5`.
- `coach_sources` is a non-null JSON map of consent family → bool; missing or unknown stored keys fall back to the defaults on read.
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

## Coach consent ("what the coach may read")

One global consent map per user (`coach_sources`), four families. The user chooses which families the coach may read into a prompt (#171, I2, Ruling 17).

| Family | Default | What the coach may use it for |
| --- | --- | --- |
| `journal` | on | Journal entries, reflections, and patterns derived from them |
| `calendar_timetable` | on | Calendar busy/free cache, declared timetable, planner structure |
| `activity_health` | **off** | Activity, sleep, attention telemetry, and health records |
| `cycle` | **off** | Menstrual-cycle context |

- **Switching a family off stops new coach reads and signals from it.** It never deletes stored data, and switching it back on resumes reads — nothing is erased or migrated.
- `consent.py` owns the family list, labels, defaults and normalization; `service.may_read(db, user_id, family)` is the one enforcement helper every future coach-context read must call. `get_coach_sources` returns the normalized map when a caller needs all families at once.
- The consent map is read through the settings seam, so a coach-context read made after the setting changes sees the new value; the map itself is logged with each context/audit entry when that layer lands (#173+).
- The Assistant cannot change consent: the `settings.update` capability does not accept `coach_sources`, so the model cannot widen its own access.

## Endpoints (`/api/settings`)

- `GET ""` — current settings (creates a defaults row if none); includes `coach_sources`.
- `PATCH ""` — partial update from `exclude_unset` fields; `coach_sources` accepts a partial per-family object (unset families keep their stored value, unknown families are `422`). Emits the `settings` Effect.

## Behavior and gotchas

- Every `update_settings` write declares the `settings` Effect through `write_effect` (ADR-0007).
- `get_push_level` / `may_initiate` / `get_coach_sources` / `may_read` create the defaults row on first read, like every other settings read.
- Existing rows are backfilled with the default map by migration `2026_10_20_coach_sources` (M2, additive).

## Frontend

- `frontend/src/pages/Settings.tsx`, `frontend/src/hooks/useSettings.ts`, `frontend/src/api/settings.ts`, `frontend/src/types/settings.ts`, `frontend/src/components/ConsentPanel.tsx` (the four switches), `frontend/src/ui/Toggle.tsx` (the switch primitive).
- There is no push-level control in the Settings UI yet; the value is editable through the `settings.update` capability and `PATCH /api/settings`.

## Tests

- Backend: `backend/tests/domains/test_settings.py`, `backend/tests/test_settings_capabilities.py`, `backend/tests/test_push_level.py` (semantics + gating of notifications, suggestions and reflections), `backend/tests/test_coach_consent.py` (consent defaults, enforcement, no deletion), `backend/tests/domains/test_coach_sources_migration.py` (M2 up/down).
- Frontend: `frontend/src/__tests__/ui-toggle.test.tsx`, `frontend/src/__tests__/components/ConsentPanel.test.tsx`.
