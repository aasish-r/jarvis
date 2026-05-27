# Phase 7: Guidelines Domain - Context

**Gathered:** 2026-05-21
**Status:** Ready for planning

<domain>
## Phase Boundary

Stand up a new `guidelines/` backend domain (models / schemas / service / router) plus a `/guidelines` management page on the frontend. Users can declare and manage two kinds of Guidelines that the planner (Phase 10) and AI day-planner (Phase 11) will honor at plan time:

- **time_budget** — category + target_minutes + period + dow_mask (e.g. "4h deep_work / day")
- **rule** — type (no_meetings_before / no_meetings_after / protect_block) + start_time / end_time + dow_mask (e.g. "no meetings before 10:00 weekdays")

Each Guideline is **soft by default** with an opt-in **hard** flag. Soft = warning when violated by AI plan; hard = blocker that the deterministic validator must reject. UI conforms to paper.design tokens via Paper MCP before any code lands.

**In scope:**
- New `guidelines` table (single table + JSON params, kind discriminator)
- New `app/domains/guidelines/` module: `models.py`, `schemas.py`, `service.py`, `router.py`
- Pydantic discriminated unions for `params` validation per `kind`
- `is_hard: bool DEFAULT 0`, `dow_mask: CHAR(7)`, `status: 'active' | 'archived'` columns
- New `/guidelines` page with two visually-grouped sections (Time Budgets / Rules)
- Modal-based create + edit (reuses Phase 6 modal patterns)
- Click-to-toggle soft/hard pill on each guideline card
- Day-of-week chip picker (M T W T F S S + Weekdays/Every day/Weekends shortcuts)
- React Query hook (`useGuidelines`) — no manual fetch
- Paper MCP token-conformance pass on all new surfaces
- Alembic migration for the new table

**Out of scope (explicitly):**
- GUIDE-05 (planner-page inline surfacing) — lives in Phase 10
- Guideline adherence metrics / weekly summary integration — lives later (Phase 11+)
- AI extraction of Guidelines from journal/Telegram text — not requested
- `frequency_budget` kind ("gym 3 days/week") — schema is forward-compatible (`kind` column accepts it without migration), but no implementation in this phase
- Translation between `effort_category` storage vocabulary and friendlier display labels — presentation concern, not data
- Guideline-to-task linking, suggestions, or prefill — separate concern
- Settings UI / per-user defaults — single-user app, not needed

</domain>

<decisions>
## Implementation Decisions

### Schema shape
- **D-01:** **Single `guidelines` table with JSON `params` column.** A single table with a `kind` discriminator (`'time_budget' | 'rule'`, with `'frequency_budget'` reserved for future) and a `params: JSON` column holding kind-specific fields. Pydantic discriminated unions in `schemas.py` validate `params` at the API boundary. Chosen over two separate tables specifically to keep future kinds (frequency_budget for "gym 3 days/week") additive — `kind` is data, not schema.
- **D-02:** **Shared columns:** `id`, `user_id`, `kind`, `is_hard BOOLEAN NOT NULL DEFAULT 0`, `dow_mask CHAR(7) NOT NULL DEFAULT 'MTWTFSS'`, `status TEXT NOT NULL DEFAULT 'active'` (`'active' | 'archived'`), `params JSON NOT NULL`, `created_at`, `updated_at`. No CHECK constraint on `kind` — keeps future kinds additive without migration.

### Params schema (per kind)
- **D-03:** **`time_budget.params`:** `{category: str, target_minutes: int, period: 'daily' | 'weekly'}`.
- **D-04:** **`rule.params`:** `{type: 'no_meetings_before' | 'no_meetings_after' | 'protect_block', start_time?: 'HH:MM', end_time?: 'HH:MM'}`. Pydantic validators enforce per-type field requirements:
  - `no_meetings_before` → requires `end_time` (the cutoff before which meetings are disallowed)
  - `no_meetings_after`  → requires `start_time` (the cutoff after which meetings are disallowed)
  - `protect_block`      → requires both `start_time` and `end_time`
- **D-05:** **`dow_mask`** is a 7-character string in fixed `MTWTFSS` order, with `-` for off-days. Defaults to `'MTWTFSS'` (every day). Examples: `'MTWTF--'` = weekdays, `'-----SS'` = weekends. Human-readable in DB rows; trivially renderable as 7 chips in the UI.

### Category vocabulary (time-budget)
- **D-06:** **`time_budget.params.category` reuses the existing `tasks.effort_category` vocabulary.** Allowed values: `'deep_work' | 'errand' | 'admin' | 'creative' | 'social' | 'exercise'`. Enforced via Pydantic `Literal[...]`. **Do NOT** introduce a parallel "focus / personal / exercise" enum from the roadmap — that creates a translation gap when Phase 11 sums `tasks.effort_category` minutes against budget targets. The Guidelines UI dropdown reuses the same option list shown in `QuickAddModal` and `ai/task_parser.py` prompts.
- **D-06a:** "Focus / personal / exercise" remains the friendly *display* vocabulary in user-facing copy (Phase 10 / Phase 11 may render `deep_work` as "Focus" in non-form contexts). That is a presentation-layer choice, not a storage choice. Phase 7 stores the `effort_category` value verbatim.

### Soft / hard semantics (locked by roadmap, restated for clarity)
- **D-07:** `is_hard: bool DEFAULT false` lives in the data model from day 1 (PITFALLS #8). Soft = AI planner prefers to honor + surfaces a violation warning in Phase 11. Hard = Phase 11 deterministic validator MUST reject any plan that violates it; re-prompt LLM up to 2x; fail-loud after that.
- **D-08:** **Click-to-toggle soft/hard pill on each guideline card.** Tapping the pill flips `is_hard` with optimistic update (PATCH `/api/guidelines/{id}`). No modal needed for this single change. Mirrors the click-to-edit pattern from Phase 6 (D-09).

### Soft delete
- **D-09:** **`status: 'active' | 'archived'` column** (matches `goals.status` convention). DELETE endpoint archives instead of hard-deleting; archived guidelines do not surface to Phase 11 planner. UI exposes a "delete" action that archives. Hard delete is not exposed to the user. (This preserves history if Phase 11 audit logs reference a guideline.)

### Management page structure
- **D-10:** **Single page at `/guidelines`** with a layout pattern similar to `Goals.tsx`:
  - Page header: "Guidelines" + (optional) inline copy explaining soft vs hard.
  - Two visually-grouped sections, each with its own `+ Add` button:
    - **Time Budgets** — list of time_budget cards
    - **Rules** — list of rule cards
  - Empty state (when no guidelines of either kind exist): a single CTA card "Set up Guidelines — tell Jarvis your time budgets and scheduling rules" with two buttons ("+ Add a budget", "+ Add a rule"). Per-section empty state when one section has items and the other doesn't: a faint "+ Add your first {budget|rule}" inline.
- **D-11:** **Modal-based create and edit.** Tapping `+ Add` in a section opens a modal pre-typed to that `kind` (no "what kind?" picker step). Tapping a card opens the same modal in edit mode with values prefilled. One modal component, two modes (create/edit), kind-locked at open time.
- **D-12:** **Soft/hard pill rendered inline on each card** (D-08, click-to-toggle). Each card also shows: kind-appropriate summary line, dow_mask chips, and an overflow menu (`...`) for archive.
- **D-13:** **Day-of-week chip picker in the modal.** Render 7 toggleable single-letter chips (M T W T F S S), with a shortcut row above (`Every day` / `Weekdays` / `Weekends`). Default selection: every day (`'MTWTFSS'`).

### Frontend data layer
- **D-14:** **`useGuidelines` hook on React Query.** Query key: `["guidelines"]`. Standard staleTime 30s. Mutations (create / update / archive / toggle is_hard) invalidate the query key. Do not repeat the manual-fetch pattern of `useBoardTasks` (Phase 6 already flagged this debt).
- **D-15:** API client module: `frontend/src/api/guidelines.ts` with `listGuidelines()`, `createGuideline(payload)`, `updateGuideline(id, patch)`, `archiveGuideline(id)`. PATCH is used for updates including the `is_hard` toggle (single endpoint, partial updates).

### Backend service / router conventions
- **D-16:** Standard domain pattern — `service.py` first arg `db: AsyncSession`, second `user_id: str`, async throughout. Router thin: `validate input → call service → return response`. Service functions: `list_guidelines`, `get_guideline`, `create_guideline`, `update_guideline`, `archive_guideline`. Mount at `/api/guidelines` with `Depends(get_current_user)`.
- **D-17:** **No AI / LLM dependency in Phase 7.** Guidelines are user-declared only. No AI extraction, no AI suggestions. Phase 11 will *consume* guidelines via service queries.

### Paper MCP design pass (locked by roadmap)
- **D-18:** **Surfaces requiring paper.design / Paper MCP mockups before code lands:**
  1. `/guidelines` page — full state (both sections populated)
  2. `/guidelines` page — empty state (single "Set up Guidelines" CTA card)
  3. Time-budget card (with dow chips, soft/hard pill, overflow menu)
  4. Rule card (with dow chips, soft/hard pill, overflow menu)
  5. Create/Edit modal — Time Budget mode (category dropdown, target_minutes input, period toggle, dow chips, hard toggle)
  6. Create/Edit modal — Rule mode (rule-type radio, time inputs that adapt to selected type, dow chips, hard toggle)

### Claude's Discretion
- Exact modal layout (single column form vs grouped sections)
- Whether the soft/hard control is a pill (one-tap toggle) inline on the card AND a control inside the modal, or only one of the two — both is the recommended default but implementer may simplify if Paper mockup says otherwise
- Whether dow_mask chips also appear *on the card* (compact M T W T F S S row with active days highlighted) vs only inside the modal — recommended on card for at-a-glance review
- Color tokens for the soft/hard pill (suggest soft = neutral / muted; hard = `accent-red` or equivalent)
- Whether time inputs use native `<input type="time">` or a custom `TimePicker` — implementer's call; native is fine
- Animation choices for archive (fade-out, optimistic remove from list)
- Whether to expose `kind` as `'time_budget' | 'rule'` or `'budget' | 'rule'` in API response (storage stays `time_budget` for forward-compat with `frequency_budget`)
- Test layout: extend `backend/tests/domains/test_guidelines.py` (new file) for service tests; `frontend/src/__tests__/Guidelines.test.tsx` for the page

### Supersessions (post-context)

- **Layout supersession:** D-10's "two visually-grouped sections" sub-decision is superseded by UI-SPEC's single combined list + filter-row layout, validated via sketch-findings-jarvis (sketch C). The backend semantics (kinds, params, soft/hard, archive) and the per-section `+ Add` action remain in force; only the page-level layout changed. See `07-UI-SPEC.md` §"Note on filter row vs CONTEXT D-10".

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Roadmap & requirements (locked)
- `.planning/ROADMAP.md` §"Phase 7: Guidelines Domain" — goal, success criteria, depends on Phase 5
- `.planning/REQUIREMENTS.md` §"Daily Planner — Manual Mode" — GUIDE-01, GUIDE-02, GUIDE-03, GUIDE-04, GUIDE-06 (note: GUIDE-05 deferred to Phase 10 by REQUIREMENTS table)
- `.planning/STATE.md` §"Key decisions locked at roadmap time" — bullets: "Guidelines default to soft (warning); hard mode is opt-in per Guideline (PITFALLS #8)" and "All UI phases (6, 7, 8, 10, 11) MUST consult paper.design via Paper MCP before coding"

### Pitfalls research (the "why")
- `.planning/research/PITFALLS.md` §"Pitfall 8: Guidelines as rigid constraints without a 'soft-mode' outlet" — explains why `is_hard: bool` lives in the data model from day 1; soft = warning, hard = validator blocker

### Prior phase context
- `.planning/phases/05-timezone-foundation/05-CONTEXT.md` — `today(db, user_id)` and `day_bounds(db, user_id, d)` helpers in `app/core/time.py`. Guidelines themselves don't bucket by "today", but Phase 11 *application* of guidelines does. No direct dependency in this phase, but Phase 11 will join.
- `.planning/phases/06-tasks-ui/06-CONTEXT.md` — Phase 6 D-09 / D-10 (click-to-edit pattern) and modal-based edit pattern; `effort_category` vocabulary used in `QuickAddModal`. Guidelines page reuses these patterns.

### Existing code (analogs to follow)
- `backend/app/domains/goals/models.py` — closest backend analog: user-scoped, status-tracked, single-table, list/get/create/update/delete service shape, mounted at `/api/goals`
- `backend/app/domains/goals/schemas.py` — request/response schema separation pattern, Pydantic `Literal` for status
- `backend/app/domains/goals/service.py` — service-function shape (`db: AsyncSession` first, `user_id: str` second, async)
- `backend/app/domains/goals/router.py` — thin router pattern with `Depends(get_current_user)` + `Depends(get_db)`
- `backend/app/domains/tasks/models.py:25` — `effort_category` source vocabulary; Pydantic `Literal` style
- `backend/app/ai/task_parser.py:22` — canonical list of effort_category values (`deep_work`, `errand`, `admin`, `creative`, `social`, `exercise`)
- `backend/app/ai/goal_decomposer.py:22` — same vocabulary, used in LLM prompts; aligning Phase 7 keeps Phase 11 prompts coherent
- `frontend/src/pages/Goals.tsx` — closest frontend analog: list page, `+ New` action, create form/modal, status-aware grouping
- `frontend/src/components/QuickAddModal.tsx` — `CyclePill` and `SelectPill` reusable picker components (rule-type chooser, period toggle, soft/hard pill all candidates)
- `frontend/src/components/InlineEdit.tsx` — click-to-edit primitive used in Phase 6
- `frontend/src/api/goals.ts` — API client module shape to mirror
- `frontend/src/hooks/useWeekTasks.ts` — React Query hook pattern (queryKey, staleTime, mutation invalidation)

### Conventions
- `CLAUDE.md` (root) — domain rules; "All DB records scoped by user_id"; alembic migration commands
- `backend/CLAUDE.md` — "Adding a New Domain" recipe (steps 1–6); domain isolation rules
- `frontend/CLAUDE.md` — React 19, TypeScript strict, Tailwind tokens, no CSS files, no inline styles
- `.planning/codebase/CONVENTIONS.md` §"Function Design" — `db: AsyncSession` first, `user_id: str` second, async everywhere
- `.planning/codebase/STACK.md` — `litellm` not used here (no AI in Phase 7); Tailwind 4 tokens (`bg-bg-card`, `border-border-default`, `text-text-primary`, `accent-gold`, `accent-red`)

### Design system
- paper.design via Paper MCP — MANDATORY before coding the surfaces enumerated in D-18

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **Goals domain (`backend/app/domains/goals/`):** Almost line-for-line analog. `models.py` shows the user-scoped + status-tracked + UUID PK + `created_at`/`updated_at` shape. `schemas.py` shows Create/Update/Response triplet + `model_config = {"from_attributes": True}` discipline. `router.py` shows thin-router pattern with `Depends(get_current_user)` and HTTPException-on-404. **Copy this shape; swap entity-specific fields.**
- **`QuickAddModal.tsx`:** Has `CyclePill` (cycle-through enum picker) and `SelectPill` (dropdown picker) components reusable for: rule-type picker, period toggle (daily/weekly), category dropdown.
- **`InlineEdit.tsx`:** Click-to-edit primitive available for the soft/hard pill toggle (or use a simple `<button>` with optimistic state).
- **React Query setup (`queryClient`):** Default staleTime 30s, retry 1 — use as-is for `useGuidelines`.
- **Tailwind tokens already in use:** `bg-bg-card`, `border-border-default`, `text-text-primary`, `text-text-secondary`, `accent-gold` (active CTA), `accent-red` (warning/destructive). Soft/hard pill: muted neutral for soft, `accent-red`-flavored for hard.
- **Goals.tsx layout (`max-w-[640px] mx-auto` + `font-serif text-[22px]` page title + `+ New goal` text-only button):** Paper-design page template — copy for Guidelines.

### Established Patterns
- **Domain isolation:** Guidelines domain MUST NOT write to other domains. Reads from `tasks.effort_category` vocabulary are *vocabulary alignment* (constants), not cross-domain reads — fine.
- **Pydantic discriminated unions:** Existing precedent for JSON `params` columns is the `events` domain (generic JSON payload, but no discrimination). Phase 7 introduces a stricter pattern: `kind` discriminator drives a Pydantic `Annotated[Union[...], Field(discriminator="kind")]` — gives typed validation at the API boundary while the column stays JSON. Plan to write this once and document in `schemas.py`.
- **API client module per domain:** `frontend/src/api/guidelines.ts` with named function exports (`listGuidelines`, `createGuideline`, `updateGuideline`, `archiveGuideline`), default-exported `api` instance for the underlying axios call.
- **React Query keys as string arrays:** `["guidelines"]` (no need to scope by user — JWT scopes server-side). Mutations call `queryClient.invalidateQueries({ queryKey: ["guidelines"] })`.
- **Timezone discipline (Phase 5):** Guidelines themselves don't bucket by "today" so they don't need `today(db, user_id)`. **But:** the `dow_mask` interpretation in Phase 11 (which day-of-week is today?) MUST use the user's timezone — that's a Phase 11 concern, flagged for downstream.

### Integration Points
- **Phase 11 consumer contract:** Phase 11 (AI Day Planner + Validator) reads guidelines via `guidelines.service.list_guidelines(db, user_id, status='active')`. Validator filters `is_hard=True` for blocker checks; soft guidelines flow through to the LLM prompt as preferences. Keep the service API stable from day 1 — Phase 9 / 11 will call it.
- **Phase 10 consumer contract:** Phase 10 (Planner Page UI) reads guidelines for inline progress + violation rendering (GUIDE-05). Same `list_guidelines` service call.
- **No telegram, journal, or extraction integration in Phase 7.** Guidelines are not extracted from text. (If a future phase wants AI extraction, it can plug into `app/ai/extraction.py` triage layer — not this phase.)
- **Tasks vocabulary alignment:** `time_budget.params.category` ⊂ values used in `tasks.effort_category`. If the `effort_category` enum changes later, both should move together — but the dependency is a vocabulary one, not a code one. Document the constraint in CONTEXT (D-06).

</code_context>

<specifics>
## Specific Ideas

- **"Wait which option is better if we also have to include rules like gym 3 days a week etc"** — user's explicit framing; surfaced the need for forward-compatible kinds. Drove the decision from two-tables → single-table-with-JSON. Frequency-budget is **deferred** for Phase 7 implementation but the schema accepts it without migration.
- The roadmap's `category` examples ("focus", "personal", "exercise") were **rejected as the storage vocabulary** in favor of the existing `effort_category` enum. The user-friendly names can re-emerge as display labels in later phases if desired (D-06a).
- Soft/hard toggle should be a **one-tap pill** on the card — explicit user-facing element, not buried in a modal.
- Day-of-week chips with shortcut row (Weekdays / Every day / Weekends) over a freeform input.

</specifics>

<deferred>
## Deferred Ideas

- **`frequency_budget` kind ("gym 3 days/week", "read 5 days/week").** Schema accepts the new `kind` value without migration; implementation belongs in a future phase. Likely shape: `params: {category, target_sessions: int, period: 'weekly' | 'monthly'}`.
- **Display-vocabulary translation** ("Focus" / "Personal" / "Exercise" friendly labels rendered over `deep_work` / `errand` / etc.). Presentation concern; address in Phase 10 / 11 if needed.
- **AI extraction of Guidelines from journal/Telegram text** ("I want 4h of deep work per day" → auto-create guideline). Future capability, plug into `app/ai/extraction.py` triage layer.
- **Adherence metrics + weekly summary integration** ("you held 4h focus 3 of 5 weekdays"). Phase 11+ concern.
- **Guideline-driven task suggestions** (suggest scheduling deep work to hit budget). Phase 11+ AI concern.
- **Hard delete** (vs archive). Not exposed to user; revisit only if archive table grows uncomfortably large.
- **Per-guideline notes / why field** (like `goals.why`). Not requested; revisit if user wants to remember the reason behind a guideline.

</deferred>

---

*Phase: 7-Guidelines Domain*
*Context gathered: 2026-05-21*
