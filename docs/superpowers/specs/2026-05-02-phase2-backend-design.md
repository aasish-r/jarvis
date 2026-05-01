# Phase 2 Backend Design — AI Extraction, Suggestions, Narration, Widgets

> Date: 2026-05-02
> Scope: All new backend endpoints, modules, tables, and AI prompts needed for Phase 2 MVP
> Companion spec: [UI Design System](2026-04-29-ui-design-system.md) — this backend spec implements the data contracts that spec requires

## 1. Design Decisions

Decisions made during the brainstorming process. Recorded here so future readers understand the reasoning.

| # | Decision | Reasoning |
|---|---|---|
| 1 | Two-pass extraction (triage → extract), on-save-only | Triage avoids wasting tokens on irrelevant domains. On-save-only keeps cost at ~$0.05/mo per user. Background-on-autosave is a future optimization if "Get insights" latency bothers users. |
| 2 | Today narration generated on page load (live) | Simplest — ~2-3s on cold load, cached after. User hits Today once in the evening. Pre-computation adds complexity for minimal gain at this scale. |
| 3 | One endpoint per widget | Widgets are user-configurable — frontend knows what to fetch. Each widget has different freshness needs. Adding new widgets is one new endpoint, no changes to existing code. |
| 4 | Weekly summary triggered on Saturday journal extract, on-demand fallback | User journals Saturday evening, summary generates, reads it Sunday morning. Summaries also serve as compressed long-term memory for AI (narration, patterns widget, push-level adaptation). On-demand fallback if no Saturday entry. |
| 5 | `user_settings` table (not JSON blob in User.preferences) | Clean separation — User stays identity/profile, user_settings holds app behavior. Proper columns for push_level, widget config, rail state. |
| 6 | Goals included in extraction prompt | User typically has 3–8 active goals (~200 tokens). Model links tasks to goals during extraction when natural, returns null when not. One pass, no post-hoc matching. |
| 7 | New `suggestions` table replacing review module | Domain tables stay clean (only confirmed data). Bell is one table query. Inline edit, type changes, and dismissal are trivial. Telegram/coaches/calendar all feed suggestions in future phases. |

## 2. Schema Changes

### 2.1 New table: `suggestions`

Replaces the concept of `pending_review` records scattered across domain tables. All AI-extracted items land here first; domain tables only get confirmed data.

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | FK → users | |
| input_source_id | FK → input_sources, nullable | journal/telegram that spawned it |
| type | string(50) | `task`, `workout`, `meal`, `sleep`, `mood`, `mental`, `event` |
| body_text | text | what the user sees/edits in the bell |
| parsed_data | JSON | structured fields from AI (`{priority, due_date, duration_minutes, ...}`) |
| goal_id | FK → goals, nullable | AI-linked goal |
| status | string(50) | `pending` → `approved` / `dismissed` |
| created_at | datetime | recency sort for bell |
| resolved_at | datetime, nullable | when approved/dismissed |

### 2.2 New table: `weekly_summaries`

Persisted weekly analysis. Serves the Weekly Summary page, `patterns` widget, `week_question` widget, and as compressed long-term memory for narration and coaching.

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | FK → users | |
| week_start | date | Monday of the week (unique together with user_id) |
| narrative | text | 3–5 sentence Fraunces-style paragraph |
| patterns | JSON | `[{observation: str, domain: str}]` |
| wins | JSON | `[str]` or null if sparse week |
| promises | JSON | `[{text: str, source_date: date}]` — self-commitments extracted |
| reflection_question | text | rotates into rail `week_question` widget |
| push_level_used | int | the push_level at generation time |
| generated_at | datetime | |

### 2.3 New table: `user_settings`

One row per user. Holds all app-behavior preferences.

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | FK → users, unique | one row per user |
| push_level | int, default 3 | 1–5 |
| enabled_widgets | JSON | `["yesterday", "open_loops", ...]` ordered array |
| rail_collapsed_by_page | JSON | `{"today": false, "journal": false, ...}` |
| created_at | datetime | |
| updated_at | datetime | |

### 2.4 Existing table changes

**`input_sources`** — no schema change. `extraction_status` values formalized: `pending` → `extracting` → `extracted` → `failed`.

**Domain tables** (`tasks`, `fitness_logs`, etc.) — unchanged. New records written only via suggestion approval flow with `status: "confirmed"`.

## 3. Extraction Pipeline

What happens when the user clicks "Get insights" on the Journal page.

### 3.1 Flow

```
User writes in journal
    │
    ▼ (3s idle debounce)
PUT /api/journal/{date}         ← autosave (repeats as user types)
    body: {text}
    returns: {input_source_id, saved_at}

    ... user keeps writing, more autosaves ...

User clicks "Get insights"
    │
    ▼
POST /api/journal/{date}/extract
    (no body — reads the already-saved input_source)
    │
    ├─ 1. Set extraction_status = "extracting"
    │
    ├─ 2. LLM call #1: Triage
    │     Input: system prompt + journal text
    │     Output: {has_tasks, has_fitness, has_nutrition, has_sleep, has_mental, has_events}
    │
    ├─ 3. LLM call #2: Extract (only triaged-true domains)
    │     Input: system prompt + journal text + active goals + triaged domains
    │     Output: array of typed items with parsed_data + optional goal_id
    │
    ├─ 4. Dismiss stale suggestions from same input_source_id (prevents duplicates on re-extract)
    │
    ├─ 5. Write new suggestions to suggestions table (status: "pending")
    │
    ├─ 6. Write audit log entries (one per LLM call)
    │
    ├─ 7. Set extraction_status = "extracted"
    │
    ├─ 8. If Saturday → trigger weekly summary generation (async, non-blocking)
    │
    └─ Return: {suggestion_count: 3}

    If extraction fails at any step:
    → Set extraction_status = "failed"
    → Return: {suggestion_count: 0}
    → Journal text is safely saved regardless
    → User can retry by clicking "Get insights" again
```

### 3.2 Key behaviors

- **Autosave and extraction are independent.** Autosave is persistence (`PUT`), extraction is AI (`POST /extract`). Extract reads from DB — no race condition.
- **Retry is natural.** If extraction fails, button resets to "Get insights", user clicks again, same `POST` fires.
- **Re-extract clears stale suggestions.** Old `pending` suggestions from the same `input_source_id` are auto-dismissed before new ones are written.
- **Goals in context.** Active goals (`id`, `name`, `description`) passed to the extract prompt. Model returns optional `goal_id` per item.
- **Push level not used in extraction.** Extraction is factual. Push level only affects presentation (narration, widget copy).

## 4. API Endpoints

### 4.1 Journal

| Method | Path | Purpose |
|---|---|---|
| `PUT` | `/api/journal/{date}` | Autosave (upsert input_source) |
| `POST` | `/api/journal/{date}/extract` | Run extraction on saved text |
| `GET` | `/api/journal/{date}` | Get entry for a date |
| `GET` | `/api/journal/recent?days=7` | Last N days of entries |

**`PUT /api/journal/{date}`** — Request: `{text: str}`. Response: `{input_source_id: str, saved_at: datetime}`. Upserts `input_sources` row (type: `"journal"`, one per user per date).

**`POST /api/journal/{date}/extract`** — No body. Reads saved input_source, runs triage + extract pipeline. Response: `{suggestion_count: int}`.

**`GET /api/journal/{date}`** — Response: `{input_source_id, text, date, extraction_status, saved_at}`.

**`GET /api/journal/recent?days=7`** — Response: array of journal entries, most recent first.

### 4.2 Suggestions (Bell)

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/suggestions` | All pending, sorted by recency |
| `GET` | `/api/suggestions/count` | Just the count (for bell badge) |
| `PATCH` | `/api/suggestions/{id}` | Inline edit → re-parse |
| `POST` | `/api/suggestions/{id}/approve` | Materialize into domain table |
| `POST` | `/api/suggestions/{id}/dismiss` | Mark dismissed |
| `POST` | `/api/suggestions/bulk` | Bulk approve/dismiss |

**`GET /api/suggestions`** — Response: flat array sorted by `created_at` desc. Each item:
```json
{
  "id": "uuid",
  "type": "task",
  "body_text": "Call amma at 9pm",
  "parsed_data": {"priority": 3, "due_date": "2026-05-02"},
  "goal_id": "uuid or null",
  "goal_name": "string or null",
  "input_source_id": "uuid",
  "created_at": "datetime"
}
```

**`GET /api/suggestions/count`** — Response: `{count: int}`. Lightweight poll for bell badge.

**`PATCH /api/suggestions/{id}`** — Request: `{body_text: str}`. Server re-parses via a targeted LLM call (re-parse prompt, not full extraction). Updates `parsed_data`, `goal_id`, `type`. Response: updated suggestion.

**`POST /api/suggestions/{id}/approve`** — Reads `type` + `parsed_data`, creates the real record in the appropriate domain table with `status: "confirmed"`. Sets `suggestion.status = "approved"`, `resolved_at = now()`. Response: `{approved: true, created_record: {table, id}}`.

**`POST /api/suggestions/{id}/dismiss`** — Sets `status = "dismissed"`, `resolved_at = now()`. Response: `{dismissed: true}`.

**`POST /api/suggestions/bulk`** — Request: `{actions: [{id, action: "approve" | "dismiss"}, ...]}`. Response: `{processed: int}`.

### 4.3 Today Page

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/today` | Narration, affirmation, question, tending block |

Response:
```json
{
  "greeting": "Good evening, Aasish.",
  "narration": "You moved 4 kilometres. You finished the auth work...",
  "affirmation": "That's a good amount of day.",
  "question": "What are you carrying from today?",
  "tending": [
    {
      "goal_id": "uuid",
      "goal_name": "Ship Jarvis MVP",
      "effort_summary": "worked on this 3 days this week"
    }
  ],
  "cached_until": "2026-05-02T23:59:59"
}
```

Backend aggregates today's domain data (fitness logs, sleep records, tasks completed, goals with activity this week). A goal counts as "touched" if any confirmed task/fitness/nutrition/sleep/mental/event record this week has its `goal_id`, or if a journal entry this week mentioned it (via suggestion linkage). Feeds aggregated data + push_level into a narration prompt. Cached per-user until any domain data changes (tracked via `max(updated_at)` across relevant tables).

### 4.4 Widgets (one endpoint per widget)

| Method | Path | Data source | LLM? |
|---|---|---|---|
| `GET` | `/api/widgets/yesterday` | Yesterday's journal from input_sources | No |
| `GET` | `/api/widgets/open-loops` | Tasks from past entries, not yet done | No |
| `GET` | `/api/widgets/patterns` | Latest weekly_summary.patterns | No |
| `GET` | `/api/widgets/body-today` | Today's fitness + nutrition + sleep records | No |
| `GET` | `/api/widgets/open-goals` | Active goals with recent effort counts | No |
| `GET` | `/api/widgets/momentum` | Per-goal effort over last 4 weeks | No |
| `GET` | `/api/widgets/streak` | Consistency data (days with any log) | No |
| `GET` | `/api/widgets/week-question` | Current reflection question from latest summary | No |
| `GET` | `/api/widgets/related-entry` | Keyword-match past entry (embeddings in Phase 3) | No (Phase 2) |
| `GET` | `/api/widgets/jarvis-memory` | Stub returning empty (real memory in Phase 4) | No |

Most are pure DB queries. `related-entry` ships with keyword-match fallback in Phase 2, upgrades to embedding similarity in Phase 3. `jarvis-memory` is a stub returning empty array.

### 4.5 Weekly Summary

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/weekly-summary?week=2026-04-28` | Get summary for a specific week |
| `GET` | `/api/weekly-summary/latest` | Most recent summary |
| `POST` | `/api/weekly-summary/generate` | Force-generate (on-demand fallback / retry) |

### 4.6 User Settings

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/settings` | Get user_settings (get-or-create with defaults) |
| `PATCH` | `/api/settings` | Update any subset (push_level, widgets, rail state) |

### 4.7 Unchanged

All Phase 1 domain CRUD (`/api/goals`, `/api/tasks`, `/api/fitness`, `/api/nutrition`, `/api/sleep`, `/api/mental`, `/api/events`, `/api/inputs`, `/api/audit`) stays as-is. Suggestion approval writes through to these domain services.

### 4.8 Removed

`/api/review/*` — replaced entirely by `/api/suggestions/*`.

## 5. AI Prompts & LLM Architecture

### 5.1 Prompt catalog

| Prompt | Trigger | Input | Output | Est. tokens (in/out) |
|---|---|---|---|---|
| Triage | Journal extract | System + journal text | `{has_tasks, has_fitness, has_nutrition, has_sleep, has_mental, has_events}` | 900 / 80 |
| Extract | After triage | System + journal text + active goals + triaged domains | Array of typed items with `parsed_data` + optional `goal_id` | 1400 / 350 |
| Re-parse | Suggestion inline edit | System + single item text + active goals | Updated `type`, `parsed_data`, `goal_id` | 800 / 120 |
| Today narration | `GET /api/today` | System + today's aggregated data + push_level + recent weekly summary | `{greeting, narration, affirmation, question}` | 1200 / 200 |
| Weekly summary | Saturday extract trigger or on-demand | System + week's journal entries + domain summaries + goals + push_level | `{narrative, patterns, wins, promises, reflection_question}` | 2500 / 600 |

### 5.2 Prompt design principles

- **Witness framing baked into system prompts.** Every prompt includes: "Describe effort, not achievement. Never grade. Absences are gentle — use '—' or omit, never warn."
- **Push level passed to narration and weekly summary only.** Extraction is factual — push level doesn't change what gets extracted, only how it's described.
- **Goals as context, not instruction.** Extract prompt says "here are the user's goals for linking" — doesn't say "find things related to goals." Model links when natural, returns null when not.
- **Structured output enforced.** All prompts use JSON mode / structured outputs. Pydantic schemas validate LLM response before writing to DB. Malformed responses → retry once → fail with audit log entry.

### 5.3 Error handling

| Failure | Behavior |
|---|---|
| Triage call fails | Skip extraction, set `extraction_status: "failed"`, return `suggestion_count: 0`. Journal text saved regardless. User retries via "Get insights". |
| Extract call fails | Same — text saved, extraction marked failed. |
| Re-parse fails (inline edit) | Return 422, keep old `parsed_data`. Frontend shows "Couldn't parse — try rephrasing." |
| Today narration fails | Return static fallback: greeting + "Jarvis is having trouble thinking right now." No affirmation/question. |
| Weekly summary fails | Mark as failed. User retries via `POST /api/weekly-summary/generate`. |
| Structured output validation fails | Retry once with same prompt. Second failure → fail the call, don't write garbage to DB. |

### 5.4 Audit logging

Every LLM call writes to `ai_audit_logs` (existing table):
```json
{
  "action": "triage | extract | reparse | narration | weekly_summary",
  "input_source_id": "uuid or null",
  "model": "deepseek-chat",
  "input_tokens": 1400,
  "output_tokens": 350,
  "latency_ms": 2100,
  "success": true,
  "error": null
}
```

### 5.5 Model configuration

All prompts use the same model (configured via `LLM_API_KEY` + `LLM_MODEL` in `.env`). No per-prompt model overrides in Phase 2. Phase 3 can add model routing via a config map in `app/ai/llm.py`.

### 5.6 Estimated monthly cost (single user, daily journaling)

| Call | Frequency | Cost/call | Monthly |
|---|---|---|---|
| Triage | 30/mo | $0.0003 | $0.009 |
| Extract | 30/mo | $0.0006 | $0.018 |
| Today narration | 30/mo | $0.0004 | $0.012 |
| Weekly summary | 4/mo | $0.003 | $0.012 |
| Re-parse (occasional) | ~10/mo | $0.0002 | $0.002 |
| **Total** | | | **~$0.05/mo** |

Family of 4: ~$0.20/month on DeepSeek V3.

## 6. Module Structure

### 6.1 New and changed files

```
backend/app/
├── ai/
│   ├── llm.py                  # exists, unchanged
│   ├── schemas.py              # exists, evolve (add triage/narration schemas)
│   ├── extraction.py           # exists as stub, implement
│   ├── prompts.py              # NEW: prompt templates for all 5 prompt types
│   └── narration.py            # NEW: Today narration + weekly summary generation
├── domains/
│   ├── journal/                # NEW domain
│   │   ├── router.py           # PUT /{date}, POST /{date}/extract, GET /{date}, GET /recent
│   │   ├── service.py          # autosave (upsert input_source), trigger extraction
│   │   └── schemas.py          # JournalSave, JournalResponse
│   ├── suggestions/            # NEW domain (replaces core/review/)
│   │   ├── models.py           # Suggestion table
│   │   ├── router.py           # GET, PATCH, approve, dismiss, bulk, count
│   │   ├── service.py          # CRUD + materialize (approve → write to domain table)
│   │   └── schemas.py          # SuggestionResponse, SuggestionEdit, BulkAction
│   ├── weekly_summaries/       # NEW domain
│   │   ├── models.py           # WeeklySummary table
│   │   ├── router.py           # GET, GET /latest, POST /generate
│   │   ├── service.py          # generate, store, retrieve
│   │   └── schemas.py          # WeeklySummaryResponse
│   └── settings/               # NEW domain
│       ├── models.py           # UserSettings table
│       ├── router.py           # GET, PATCH
│       ├── service.py          # get-or-create-default, update
│       └── schemas.py          # UserSettingsResponse, UserSettingsUpdate
├── widgets/                    # NEW top-level module
│   ├── router.py               # registers all GET /api/widgets/* routes
│   ├── yesterday.py
│   ├── open_loops.py
│   ├── patterns.py
│   ├── body_today.py
│   ├── open_goals.py
│   ├── momentum.py
│   ├── streak.py
│   ├── week_question.py
│   ├── related_entry.py        # keyword match fallback (Phase 2)
│   └── jarvis_memory.py        # stub returning empty (Phase 2)
└── core/
    ├── review/                 # REMOVED (replaced by suggestions)
    └── inputs/                 # exists, unchanged
```

### 6.2 Boundary reasoning

- **`journal/` is a domain, not part of `core/inputs/`.** Journal has its own UX (autosave, extract trigger, date-based retrieval). Journal service composes `inputs.service` for storage — doesn't duplicate it.
- **`suggestions/` is a domain, not part of `ai/`.** AI writes suggestions, but the suggestion lifecycle (pending → approve/dismiss, inline edit, materialization) is its own domain with CRUD and business rules.
- **`widgets/` is top-level, not a domain.** Widgets don't own data — they're read-only aggregators that reach into other domains. Sit alongside `ai/` and `domains/`.
- **`ai/prompts.py` centralizes prompt templates.** All 5 prompt types in one file. Each is a function taking context and returning the messages array. Easy to iterate on prompts without touching service logic.

### 6.3 Dependency flow

```
router → service → ai/ (for LLM calls)
                 → other domain services (for data reads)
                 → own models (for writes)
```

No circular dependencies. Extraction engine reads goals via `goals.service`, writes via `suggestions.service`. Narration service reads across domains but writes nothing.

### 6.4 Removed code

- `core/review/` — router.py, service.py, both deleted
- Review router unregistered from `main.py`
- `ai/extraction.py` stub replaced with real implementation (same file, same class name)

### 6.5 Migration

One Alembic migration adding three tables (`suggestions`, `weekly_summaries`, `user_settings`). No changes to existing tables. The `core/review/` removal is code-only — it never had its own table.
