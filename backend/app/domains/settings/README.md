# Settings domain

Owns per-user preferences — push level, coach consent, planner setup. (The backend Widgets and `enabled_widgets` were removed in #578.) This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `UserSettings`.
- `schemas.py` — `UserSettingsResponse`, `UserSettingsUpdate` (partial update), `CoachSources`, `CoachSourcesUpdate`, `CoachMethods`, `CoachMethodsUpdate`.
- `service.py` — `get_or_create`, `update_settings`, `get_push_level`, `may_initiate`, `get_coach_sources`, `may_read`, `get_coach_methods`.
- `push.py` — push-level semantics: `Initiation`, `PUSH_LEVELS`, `semantics`, `allows_initiation`, `directness_guide`. Pure (no DB imports) so copy prompts can use it.
- `consent.py` — coach-consent semantics: `ConsentFamily`, `CONSENT_FAMILIES`, `DEFAULT_COACH_SOURCES`, `normalize_coach_sources`, `allows_read`, `enabled_families`. Pure.
- `methods.py` — optional coaching-method storage contract: `COACH_METHOD_KEYS`, `DEFAULT_COACH_METHODS` (all on), `normalize_coach_methods`. Pure; owns the keys so settings never imports coaching.
- `surfaces.py` — the views an owner added to their own pages (#573): `SURFACE_NAMES` (`home`, `health`), the `SURFACE_VIEW_IDS` allowlist, `default_surfaces`, `normalize_surfaces`. Pure.
- `router.py` — HTTP surface mounted at `/api/settings`.
- `GET /api/settings/home-screens` (phone read) — accepts a user JWT or a paired device token (`get_user_from_jwt_or_device`) and returns `{screens: [[{view_id, props, component_id, title, params, summary}]]}`: `surfaces.home` with the same `summary` the conversation API attaches (`app/ai/view_summaries.py`), titles from `SURFACE_VIEW_TITLES`. The Android Home pager shows these as screens 2+.

## Model and invariants

- Exactly one `UserSettings` row per user (`user_id` unique); `get_or_create` lazily creates it with defaults.
- `push_level` defaults to `3` and the update schema constrains it to `1..5`.
- `coach_sources` is a non-null JSON map of consent family → bool; missing or unknown stored keys fall back to the defaults on read.
- `coach_methods` is a non-null JSON map of optional coaching method → bool, defaulting to all five on; missing or unknown stored keys normalize to the default on read.
- `rail_collapsed_by_page` defaults to `{}`; it is legacy state from the deleted Companion Rail (ADR-0017) and is retained but no longer read by any surface. `show_planner_setup` defaults to `True`.
- `health_page` defaults to `{}`: the viewer's Health page arrangement and tip history (#555, ADR-0061), `{"profiles": {owner_id: {"pinned": [card keys], "hidden": [card keys]}}, "tips": {tip key: ISO date last shown}}`. Written only by `set_health_card_placement` (Pin to top / Hide, newest pin first; emits `settings`) and `record_health_tip_shown`; read by `get_health_page_state`. Cards themselves are never stored.
- `money_occasion_dismissed` defaults to `[]`: ISO days whose Money "one occasion?" card the owner answered "Not together" (#574). Written by `set_money_occasion_dismissed` (emits `finance`), read by `get_money_occasion_dismissed`; kept to the latest 200.
- `surfaces` (#573) is a non-null JSON map `{"home": [[{view_id, props}]], "health": [[...]]}`: each surface is a list of **screens**, each screen an ordered list of added views. Home's screen 1 is Today and is not stored, so `home[0]` is screen 2; Health reuses the same shape for "Add to Health". `PATCH /api/settings` takes `surfaces` with any subset of the surfaces; a surface sent replaces that surface's whole screen list, the others keep their value. A `view_id` outside the one allowlist of self-fetching views (`tasks.whiteboard`, `planner.dayCalendar`, `fitness.weight_trend`) is a 422, an empty screen is dropped, and a stored id that later leaves the allowlist is ignored on read.
- `memory_enabled` (`"Let Jarvis remember things"`, #290) defaults to `True`; it gates **new** memory saves only. Existing facts stay visible and are still injected into the Assistant's context when it is off.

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
| `coaching/board.observe_board` ambient line + item suggestions on the whiteboard (#222) | `BOARD` | 3 |
| Future unprompted plan-change proposals (no producer yet; #176/#182) | `PLAN_CHANGE` | 5 |

Suppressed producers write nothing and return `None` / `[]`. The board's quiet observation is not gated: it renders on a surface the user opened at every level, and only the ambient line and the suggestions are gated. The board has no learning card (#552).

Not gated, because they are user-configured reminders or user-initiated surfaces rather than coach agenda:
- task reminders (`task_reminder`, `task_due`) and planner reminders (`slot_lead`, `slot_start`, `focus_checkin`; the retired `task_checkin` can still exist only as a pending row from before the slot-type collapse);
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

## Coach methods (#184)

The optional coaching strategies are a per-user preference (#184, Ruling 22). The
catalogue itself lives in `app.domains.coaching.methods`; this domain stores only
the on/off map:

| Method key | Default |
| --- | --- |
| `anchor_if_then` | on |
| `smallest_step` | on |
| `obstacle_contrast` | on |
| `coping_plan` | on |
| `fresh_start` | on |

- `coach_methods` behaves like `coach_sources`: it is a JSON map, normalized on
  read, and a partial `PATCH` changes only the methods sent. Unknown keys are
  `422` because `CoachMethodsUpdate` forbids extras.
- **Core rules are not here.** Ask don't prescribe, reason-bearing resolution,
  honest numbers and no shame mechanics are fixed structure, not a preference;
  they cannot be stored, switched off, or widened by the Assistant.
- `service.get_coach_methods(db, user_id)` is the read helper; the
  `coaching.methods` capability and `describe_enabled_methods` consume the same
  normalized map.
- v1 has no per-goal overrides: one global set per user.

## Endpoints (`/api/settings`)

- `GET ""` — current settings (creates a defaults row if none); includes `coach_sources`, `coach_methods` and `memory_enabled`.
- `PATCH ""` — partial update from `exclude_unset` fields; `coach_sources` and `coach_methods` accept a partial object (unset keys keep their stored value, unknown keys are `422`). Emits the `settings` Effect.

## Behavior and gotchas

- Every `update_settings` write declares the `settings` Effect through `write_effect` (ADR-0007).
- `get_push_level` / `may_initiate` / `get_coach_sources` / `may_read` / `get_coach_methods` create the defaults row on first read, like every other settings read.
- `get_memory_enabled(db, user_id)` is the read-only memory-pause seam: a plain select defaulting to `True`, with **no** `get_or_create` write. The turn-context digest calls it, and `memory.remember` refuses (without writing) when it is false. The Assistant cannot toggle it (`settings.update` does not accept `memory_enabled`); only the user's Settings surface does.
- `memory_enabled` is added by migration `2026_10_27_memory_enabled` (additive, backfilled true for existing rows).
- Existing rows are backfilled with the default map by migration `2026_10_20_coach_sources` (M2, additive). `coach_methods` has **no migration in #184**; the additive column must be added to `user_settings` before deploy (the test harness creates tables with `create_all`).

## Frontend

- `frontend/src/pages/Settings.tsx` (a rail of six sections beside one section's panels; addresses `/settings/<section>`, `/settings` opens You, `/settings?gcal=…` opens Connections; a list-then-section layout on a phone), `frontend/src/components/settings/` (`SettingsRail`, `SettingsSectionPanels`), `frontend/src/hooks/useSettingsSectionStates.ts` (the rail's one-line state per section, from queries the panels already run), `frontend/src/lib/settingsSections.ts`, `frontend/src/hooks/useSettings.ts`, `frontend/src/api/settings.ts`, `frontend/src/types/settings.ts`, `frontend/src/components/ConsentPanel.tsx` (the four switches), `frontend/src/components/CoachMethodsPanel.tsx` (the five method toggles and the push-level select), `frontend/src/ui/Toggle.tsx` (the switch primitive).
- The Coach section's `CoachMethodsPanel` has the push-level control (Witness … Rigorous); the same value is editable through the `settings.update` capability and `PATCH /api/settings`.

## Tests

- Backend: `backend/tests/domains/test_settings.py`, `backend/tests/test_settings_capabilities.py`, `backend/tests/test_push_level.py` (semantics + gating of notifications, suggestions and reflections), `backend/tests/test_coach_consent.py` (consent defaults, enforcement, no deletion), `backend/tests/domains/test_coach_sources_migration.py` (M2 up/down), `backend/tests/domains/test_coach_methods.py` and `backend/tests/test_capabilities_coaching_methods.py` (#184 method set).
- Frontend: `frontend/src/__tests__/ui-toggle.test.tsx`, `frontend/src/__tests__/components/ConsentPanel.test.tsx`. `frontend/src/__tests__/pages/Settings.test.tsx` and `frontend/src/__tests__/components/settings/` (rail, sections, state lines).

