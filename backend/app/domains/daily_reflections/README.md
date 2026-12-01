# Daily reflections domain

Owns the once-a-day AI reflection: a short narrative and one reflection question for a user's local calendar date. Since #185 the *content* is coach-owned: the daily summary is the coach's observation surface (Ruling 14/20, tier 2), and this domain owns its storage and its HTTP read. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `DailyReflection`, the persisted day reflection, including the day's `digest_items` snapshot.
- `schemas.py` — `DailyReflectionResponse` (the digest snapshot is part of the response).
- `service.py` — read and lazy generation (`get_by_day`, `get_latest`, `generate_if_missing`).
- `router.py` — HTTP surface, mounted at `/api/daily-reflections`.

## Model and invariants

- Table `daily_reflections`; one row per `(user_id, date)` (`uq_user_daily_reflection`).
- Fields: `date`, `narrative`, `reflection_question`, `push_level_used`, `digest_items`, `generated_at`.
- `digest_items` is a JSON list, default `[]`, holding the coach-selected observations exactly as the digest endpoint returns them (`id`, `kind`, `statement`, `question`, `status`, `carried_from`, `answer_reason`). It is a frozen snapshot: the summary is generated once and must not drift when the underlying signal changes.
- Generation is idempotent: `generate_if_missing` returns the existing row for a date without calling the LLM, and never rewrites `digest_items`.

## Endpoints (`/api/daily-reflections`)

- `GET ""?date=YYYY-MM-DD` — the saved reflection for that date, including `digest_items`; **404** when none exists.
- The router is read-only. Generation is triggered by the scheduler, not by HTTP.
- The answerable digest has its own surface: `GET /api/coaching/digest` and `POST /api/coaching/digest/{item_id}/answer` (coaching domain).

## Coach-owned content (#185/#186)

- `daily_reflections` must not import coaching. The orchestration lives in `app/ai/coaching_digest.py`:
  `generate_daily_with_digest(db, user_id, local_date, user_name, llm=...)` builds the day's digest through `coaching.digest.build_digest`, keeps only the coach items the digest API returns (`coaching.digest.coach_digest`: no journal prompts, no `accepted` or `retired` rows), then calls `generate_if_missing(..., digest_items=[...])`; `generate_digest_for_user` assembles the digest alone.
- `generate_if_missing` reads `push_level` from the settings domain, aggregates the day via `app.ai.narration.aggregate_day`, passes the digest to `daily_reflection_prompt`, calls the LLM through the injected `LLMClient` (defaulting to `get_llm_client()`), and logs the call to the audit domain.
- `aggregate_day` collects the day's completed tasks, fitness, sleep, nutrition and wellbeing. It has no `mental` key: mood logging was removed (#550).
- `daily_reflection_prompt` may reference at most the supplied digest items. It must not invent an observation from `day_data`, and it never says "you promised".
- Every generated reflection declares the `journal` Effect (`write_effect(EffectResource.journal)`); the `journal` resource owns the `journal-reflections` query key. The scheduler path collects it but never drains it.
- The scheduler's `_scheduled_reflections_job` (`app/core/scheduler.py`) runs every minute and, at **22:00 local** for each user's timezone, generates the summary. The scheduler is expected to call `app.ai.coaching_digest.generate_daily_with_digest` (the digest and summary together); the same job at 23:00 extracts journal entries and creates the next-day reminder.
- No notification row is written by the digest or the summary.

## Assistant read (T2/#301)

- `reflections.daily` (`app/ai/capabilities/reflections.py`) reads the stored row for a local date (default `CapabilityContext.today`, then the latest via `service.get_latest`). It returns the narrative, reflection question and push level as prose plus structured fields.
- The read is a pure query: it never calls `generate_if_missing`, so asking the Assistant what it said cannot create a reflection or make an LLM call. Owner scoping is the `user_id` filter in `get_by_day`/`get_latest`.
- A missing period answers honestly ("Nothing generated for … yet") instead of generating on read.

## Frontend

- `frontend/src/components/DailyReflection.tsx`, rendered by `frontend/src/pages/Journal.tsx`.
- API/types: `frontend/src/api/journal.ts` (`getDailyReflection`), `frontend/src/types/journal.ts`.
- The digest itself is a wave-3 surface (`frontend/src/pages/Journal*`); the backend contract is the coaching digest router above.

## Tests

- `backend/tests/domains/test_daily_reflections.py` — uniqueness, idempotent generation, route 200/404, migration dedupe, digest persistence/serialization, prompt grounding.
- `backend/tests/test_narration_wellbeing.py` — `aggregate_day` (wellbeing grounding, completion-time tasks, no `mental` key).
- `backend/tests/domains/test_coaching_digest.py` and `backend/tests/test_coaching_digest_routes.py` — digest assembly and its HTTP surface.
