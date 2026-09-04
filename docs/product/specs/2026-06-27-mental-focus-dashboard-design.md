# Mental Focus Dashboard

**Date:** 2026-06-27
**Status:** Draft for review

## Goal

Replace the placeholder at `/fitness?tab=mental` with a useful focus dashboard that answers:

- How many focused hours did I get?
- How good was that focus?
- Where did time slip during planned focus blocks?
- Which focus-improvement habits did I actually do?

The screen uses the selected **Daily Ledger** direction: clear daily totals, planner-block rows, ranked distractions, a small improvement checklist, and a daily progress heatmap that matches the physical fitness page's visual language.

## Scope

Build inside the existing `Fitness -> Mental` tab. Do not add a new nav item or new phone-specific code path.

V1 includes:

- Today's focus stats.
- Planner focus/task blocks correlated with wellbeing distraction data.
- Ranked "where time slipped" list from wellbeing rollups/events.
- Manually configurable focus-improvement tasks.
- Daily completion state for those tasks.
- Auto-completion when journal extraction explicitly detects a completed habit, e.g. "I meditated today."

Out of scope:

- Browser-extension changes.
- New AI coach chat.
- Historical trend deep dive beyond a compact week summary if cheap.

## Data Sources

### Planner

Use committed planner slots for the selected day:

- `block_type in ("focus", "task")` counts as planned focus work.
- `start_time`, `end_time`, `title`, attached task titles, and effort category drive the block labels.

### Wellbeing

Use existing `app.domains.wellbeing.service.summary(...)`.

Pass planner block windows into `focus_blocks` so the summary returns `focus_block_compliance`.

Phone app usage is already part of the same wellbeing stream via `platform="android"` and `app_package`. The mental dashboard should render source-agnostic labels and not split the UI into separate web/phone modes:

- web domain when `domain` exists, e.g. `x.com`
- app package or friendly app name when `app_package` exists, e.g. `Instagram`
- collapse equivalent sources into one label where that makes sense, e.g. `youtube.com` and `com.google.android.youtube` both read as `YouTube`

### Historical Progress

The new heatmap and distraction trend need a daily series, not just the selected-day dashboard.

Add a compact mental-history read path that can be served either:

- as a separate `GET /api/mental/focus-history?weeks=12` endpoint, or
- as a `history` object in the existing dashboard response if that stays simpler to wire.

The payload should include:

- daily focus minutes for the heatmap
- daily distraction opens and slipped minutes for the trend chart, aggregated across web and phone sources
- enough date context to render the same month/day labels used by the physical fitness heatmap

Keep the shape intentionally small. This is for one card and one compact chart, not a general analytics feed.

### Mental Logs

Reuse `mental_fitness_logs` for manual focus/reflection sessions where possible:

- `duration_minutes` = focused minutes when manually logged.
- `mood_score` or a new explicit quality field can represent focus quality.
- `distraction_count`, `flow_state`, and notes remain useful.

Keep schema changes minimal. Prefer deriving focus hours from planner + wellbeing + manual logs before adding new tables for sessions.

## New Focus-Improvement Tasks

Add a small mental-domain habit model.

### `mental_focus_habits`

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| user_id | FK users | |
| title | string | `10m meditation`, `Phone away`, `Site blocker on` |
| match_keywords | JSON/text nullable | simple phrases for journal auto-match |
| active | bool | hidden when false |
| sort_rank | int | manual order |
| created_at | datetime | |
| updated_at | datetime | |

### `mental_focus_habit_completions`

| Column | Type | Notes |
|--------|------|-------|
| id | uuid PK | |
| habit_id | FK mental_focus_habits | |
| user_id | FK users | |
| date | date | user's local date |
| status | string | `done` or `skipped` if needed later |
| source | string | `manual` or `journal` |
| source_id | FK input_sources nullable | journal entry that triggered it |
| evidence | text nullable | short source phrase, e.g. `meditated today` |
| created_at | datetime | |

Unique constraint: `(user_id, habit_id, date)`.

If a user manually unticks an auto-completed habit, delete the completion row. No separate override table unless this becomes annoying.

## Journal Auto-Completion

When a journal entry is extracted, after existing suggestions are created/updated:

1. Load active `mental_focus_habits` for the user.
2. Run deterministic matching against each habit's `match_keywords`.
3. Upsert `mental_focus_habit_completions` for matches.

Keep this separate from pending suggestions. Focus habits are low-risk state, so completion can be direct if evidence is explicit.

Rules:

- Only mark done for past-tense/completed statements: "I meditated", "kept my phone away", "used the blocker".
- Do not mark done for intent: "I should meditate", "tomorrow I will meditate".
- Store evidence text for review in the UI.
- If multiple habits match, complete each.
- Do not create new habit definitions from journal text in V1.

V1 matching:

- Start with deterministic keyword matching against `match_keywords`.
- Add LLM extraction only if keyword matching is too brittle.

This is intentionally boring. "I meditated today" should not require a new AI pipeline if a user's habit has keyword `meditated`.

## API

Add mental dashboard endpoints under `/api/mental`.

```text
GET /api/mental/focus-dashboard?date=YYYY-MM-DD
```

Returns:

```json
{
  "date": "2026-06-27",
  "stats": {
    "planned_focus_minutes": 240,
    "actual_focus_minutes": 200,
    "quality_score": 4.1,
    "distraction_opens": 24,
    "slipped_minutes": 52
  },
  "blocks": [
    {
      "id": "block-id",
      "start_time": "09:00",
      "end_time": "10:30",
      "title": "Deep work: Planner polish",
      "planned_minutes": 90,
      "focused_minutes": 71,
      "slipped_minutes": 19,
      "opens": 7,
      "top_distraction": "x.com"
    }
  ],
  "top_distractions": [
    {
      "label": "x.com",
      "opens": 18,
      "active_minutes": 37,
      "context": "mostly during 09:00 block"
    }
  ],
  "habits": [
    {
      "id": "habit-id",
      "title": "10m meditation",
      "done": true,
      "source": "journal",
      "evidence": "meditated today"
    }
  ]
}
```

Habit CRUD:

```text
GET    /api/mental/focus-habits
POST   /api/mental/focus-habits
PATCH  /api/mental/focus-habits/{id}
DELETE /api/mental/focus-habits/{id}

PUT    /api/mental/focus-habits/{id}/completion?date=YYYY-MM-DD
DELETE /api/mental/focus-habits/{id}/completion?date=YYYY-MM-DD
```

Historical progress:

```text
GET /api/mental/focus-history?weeks=12
```

Returns:

```json
{
  "weeks": [
    {
      "days": [
        {
          "date": "2026-06-27",
          "focus_minutes": 120,
          "distraction_opens": 8,
          "slipped_minutes": 19
        }
      ]
    }
  ],
  "series": [
    {
      "date": "2026-06-27",
      "distraction_opens": 8,
      "slipped_minutes": 19
    }
  ]
}
```

## UI

Route: `/fitness?tab=mental`

Layout:

```text
Fitness
Physical | Mental

Today
[ Focus time ] [ Quality ] [ Distractions ] [ Slipped ]

Focus minutes
[ heatmap ]

Improve focus
[x] Phone away  [x] 10m meditation  [ ] Site blocker on

Distractions over time
[ compact chart ]

Focus Blocks vs Distractions
09:00 Deep work: Planner polish     71m focused
      X opened 7x · 19m slipped
11:00 Admin block                   42m focused
      YouTube 2x · 8m slipped
14:00 Backend cleanup               71m focused
      clean block

Where time slipped
x.com      18 opens   37m active   mostly during 09:00 block
YouTube     4 opens   12m active   after lunch
Reddit      6 opens    9m active   between planned blocks

Note: X spikes when the first focus block is vague.
```

Examples in the distraction list can be web domains or Android app names, whichever is the friendliest label for the source.

Interaction:

- The heatmap is the primary progress view. It uses the same card-first treatment, warm borders, and compact month/day labels as the physical fitness movement graph.
- Habit checkbox toggles daily completion.
- Small `Manage` button opens an inline editor or compact popover.
- Habit editor fields: title, optional keywords, active/inactive.
- Auto-completed habit shows a tiny `from journal` label and evidence on hover/click.
- The distraction chart stays compact and secondary. It should read as a trend cue, not a full analytics panel.

Style:

- Match existing warm Jarvis cards and stat row.
- Use `bg-bg-card`, `border-border-subtle`, `accent-gold`, Fraunces header.
- Keep the mental tab single-column and card-first; do not introduce a split dashboard layout.
- Do not introduce a charting library for V1. Simple bars are enough.

## Error Handling

- If no planner blocks exist, show "No planned focus blocks today" and still show wellbeing distractions.
- If no wellbeing data exists, show planned/manual focus data and "No passive distraction data yet."
- If no habits exist, seed three defaults client-visible through backend creation on first read:
  - Phone away
  - 10m meditation
  - Site blocker on
- If journal auto-completion fails, log and leave extraction successful. Habit completion is auxiliary.

## Tests

Backend:

- Dashboard correlates planner focus blocks with wellbeing focus compliance.
- Dashboard includes web domains and app-package entries without branching by source type.
- Manual habit completion upserts one row per date.
- Journal text "I meditated today" completes a habit with keyword `meditated`.
- Journal text "I should meditate tomorrow" does not complete it.

Frontend:

- Mental tab renders dashboard stats.
- Mental tab renders a daily focus heatmap card above the habit controls.
- Block rows show slipped minutes and top distraction.
- Mental tab renders a compact distraction trend chart.
- Mental tab treats Android app distractions the same as web distractions in labels and grouping.
- Habit checkbox calls completion endpoint.
- Auto-completed habit renders `from journal` evidence.

## Files Expected

Backend:

- `backend/app/domains/mental/models.py`
- `backend/app/domains/mental/schemas.py`
- `backend/app/domains/mental/service.py`
- `backend/app/domains/mental/router.py`
- new Alembic migration
- journal extraction hook in `backend/app/domains/journal/service.py`

Frontend:

- `frontend/src/pages/Fitness.tsx`
- `frontend/src/components/MentalFocusDashboard.tsx`
- `frontend/src/api/mental.ts`
- `frontend/src/hooks/useMentalFocusDashboard.ts`
- `frontend/src/types/api.ts`
- focused tests
