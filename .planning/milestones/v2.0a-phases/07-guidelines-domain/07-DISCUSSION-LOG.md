# Phase 7: Guidelines Domain - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-21
**Phase:** 07-Guidelines Domain
**Areas discussed:** Schema shape, Rule params + dow_mask, Category vocabulary, Management page structure, Loose-end implementation choices

---

## Schema shape (1 table vs 2)

| Option | Description | Selected |
|--------|-------------|----------|
| Single table + JSON params | One `guidelines` table, `kind` discriminator + JSON `params`. Pydantic discriminated unions at boundary. Mirrors `events` domain. | ✓ |
| Two separate tables | `time_budgets` + `rules`, fully typed columns. Cleaner SQL for Phase 11 validator; duplicated CRUD. | (initially picked, then revised) |
| Single table, sparse typed columns | All possible fields as nullable columns. Wide sparse table; new kinds = migrations. | |

**User's choice:** Single table + JSON params (after reframing).
**Notes:**
- Initial selection in the AskUserQuestion UI was "two tables", but the user immediately followed up: "Wait which option is better if we also have to include rules like gym 3 days a week etc".
- That follow-up surfaced a new constraint (frequency-style kinds like "gym 3 days/week") that two-tables handles poorly (third table or schema migration per kind), but single-table-with-JSON handles trivially (`kind = 'frequency_budget'` with new params shape, no migration).
- User then explicitly redirected: "Go to single table with json".
- Final decision: single table + JSON params, with `frequency_budget` reserved as a future `kind` (no implementation in Phase 7).
- Locked the soft/hard discussion (PITFALLS #8) as already-decided — `is_hard: bool DEFAULT false` is a shared column from day 1.

---

## Rule params + dow_mask shape

| Option | Description | Selected |
|--------|-------------|----------|
| Reusable `start_time` + `end_time` keys + dow_mask string `'MTWTFSS'` | Rules collapse into one Pydantic schema; only `type` discriminates. Human-readable dow_mask. | ✓ |
| Type-specific keys per rule + dow_mask integer bitmask | Three discriminated rule variants in Pydantic; INT bitmask for dow. | |
| Reusable keys + integer bitmask | Mix: cleaner Pydantic, compact dow_mask. Slightly inconsistent stringy-JSON + binary mask. | |

**User's choice:** Reusable `start_time`/`end_time` keys + 7-char dow_mask string.
**Notes:**
- Reframed for the single-table/JSON decision: this question now defines the **JSON params shape per kind**, not table columns.
- `time_budget.params`: `{category, target_minutes, period}`.
- `rule.params`: `{type, start_time?, end_time?}` with type-driven Pydantic validation (`no_meetings_before` requires `end_time`; `no_meetings_after` requires `start_time`; `protect_block` requires both).
- `dow_mask`: 7-char string in `MTWTFSS` order, `-` for off-days. Default `'MTWTFSS'`.

---

## Category vocabulary (time-budget)

| Option | Description | Selected |
|--------|-------------|----------|
| Reuse `tasks.effort_category` vocabulary (deep_work / errand / admin / creative / social / exercise) | Phase 11 sums minutes by category against budget targets with no translation. UI matches QuickAddModal. | ✓ |
| Roadmap vocabulary (focus / personal / exercise) | Simpler, but Phase 11 needs a fuzzy translation map. | |
| Freeform TEXT (like `goals.category`) | Maximum flexibility; brittle aggregation (any typo breaks the rollup). | |

**User's choice:** Reuse `effort_category` vocabulary.
**Notes:**
- Codebase scout surfaced the existing 6-value enum used in `task_parser.py`, `goal_decomposer.py`, and AI prompts. Mismatch with the roadmap's "focus / personal / exercise" wording was flagged before the question.
- Friendly display labels ("Focus" instead of "deep_work") deferred as a presentation-layer concern.

---

## Management page structure

| Option | Description | Selected |
|--------|-------------|----------|
| Two visually-grouped sections, modal-based create/edit | Sections "Time Budgets" and "Rules", each with `+ Add` that opens a kind-locked modal. | ✓ |
| One unified list with type filter | Mixed list + filter chips. One `+ Add` that asks kind first. | |
| Tabbed views (Time Budgets / Rules) | Top tabs switch between two pages. | |

**User's choice:** Two visually-grouped sections, modal-based create/edit.
**Notes:**
- Page lives at `/guidelines`; layout mirrors `Goals.tsx` (max-w-[640px], serif h1, text-only `+ Add`).
- Empty state: single "Set up Guidelines" CTA card with two buttons (`+ Add a budget`, `+ Add a rule`).
- Modal is one component with create/edit mode; `kind` is set at open time, not picked inside the modal.

---

## Loose-end implementation choices

| Option | Description | Selected |
|--------|-------------|----------|
| `status: 'active' | 'archived'` column (soft-delete) | Like `goals.status`. DELETE archives instead of hard-deleting. | ✓ |
| Soft/hard pill on card is click-to-toggle | One-tap PATCH with optimistic update. No modal for this single change. | ✓ |
| Day-of-week chips picker in modal (M T W T F S S + shortcuts) | Toggleable letter chips with `Every day` / `Weekdays` / `Weekends` shortcut row. | ✓ |
| Frontend `useGuidelines` hook on React Query | Don't repeat manual-fetch debt from `useBoardTasks`. | ✓ |

**User's choice:** All four.
**Notes:** All locked into D-08 / D-09 / D-13 / D-14 in CONTEXT.md.

---

## Claude's Discretion

- Exact modal layout (single column vs grouped sections)
- Whether the soft/hard control appears both as inline pill AND inside the modal, or only one
- Whether dow_mask chips also appear on the card (recommended yes for at-a-glance review)
- Tailwind color tokens for soft/hard pill (suggest neutral for soft, `accent-red` for hard)
- Native `<input type="time">` vs custom TimePicker
- Animation for archive (fade-out, optimistic remove)
- API field name (`time_budget` vs `budget` in responses); storage stays `time_budget` for forward-compat
- Test file layout

## Deferred Ideas

- **`frequency_budget` kind** — "gym 3 days/week", "read 5 days/week". Schema accepts without migration. Implementation deferred.
- **Display vocabulary translation** ("Focus" over `deep_work`). Presentation-layer concern for Phase 10/11.
- **AI extraction of Guidelines from text.** Future capability via `app/ai/extraction.py` triage.
- **Adherence metrics + weekly summary integration.** Phase 11+ concern.
- **Guideline-driven task suggestions** (e.g. "you have 1.5h of focus budget left today, schedule X"). Phase 11+ AI concern.
- **Hard delete UI.** Not exposed; revisit only if archive table bloats.
- **Per-guideline `why` / notes field** (like `goals.why`). Not requested.
