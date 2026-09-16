# Implementation Plan — Recurring Slots + Witness-First Momentum

> Date: 2026-09-16
> Spec: `docs/product/specs/2026-09-16-recurring-slots-momentum-design.md`
> Mockup: `docs/product/mockups/2026-09-16-recurring-slots-momentum-mockup.html`

## Contract freeze

These shapes are frozen so the backend and frontend tracks can be built in parallel.

### Recurrence payload (shared)

```
RecurrenceInput {
  freq: "daily" | "weekly" | "monthly"
  interval: number = 1            // 1..52
  weekdays: number[] = []         // 0=Mon..6=Sun, weekly only
  month_day: number | null        // 1..31, monthly only
  until: "YYYY-MM-DD" | null
  count: number | null
}
```

`weekdays: [0,1,2,3,4]` with `freq:"weekly"` is the Weekday preset.

### Field additions

- `TimeBlockOut` += `series_id: string | null`, `recurrence: RecurrenceOut | null`.
- `SlotCreateRequest` += `recurrence?: RecurrenceInput | null`.
- `SlotUpdateRequest` += `recurrence?: RecurrenceInput | null`, `scope?: "this" | "following" | "all"`, `clear_recurrence?: boolean`, `occurrence_date?: string`.
- REST `DELETE /planner/slots/{id}?scope=this|following|all`.

### New REST

- `POST /planner/slots/{id}/complete` → `CompletionOut`
- `GET /planner/momentum?date=` → `MomentumOut`

### New capabilities

`planner.show_day` (read), `planner.complete_slot` (write), `planner.start_focus` (write), `planner.finish_focus` (write), hidden `planner.undo_focus_start`, hidden `planner.restore_focus`.

### New view component

`planner.dayCalendar`, form `pane`, payload `{ date: string }`; actions `complete`, `update_slot`, `delete_slot`, `create_slot`.

---

## Phase 1 — Backend (Agent A)

**Files (sole owner):**

- `backend/app/domains/planner/models.py` — `SlotSeries`, `TimeBlock.series_id`.
- `backend/app/domains/planner/recurrence.py` (new) — `occurrence_dates()`, `cadence_label()`, `ensure_series_materialized()`.
- `backend/app/domains/planner/service.py` — `create_series`, `update_series`, `delete_series`, `detach_occurrence`, `update_occurrence_with_scope`, `complete_slot`, `momentum()`.
- `backend/app/domains/planner/schemas.py` — recurrence + completion + momentum schemas; `TimeBlockOut` fields.
- `backend/app/domains/planner/router.py` — complete + momentum routes; recurrence query params.
- `backend/app/domains/planner/compute_day.py` — call `ensure_series_materialized` before `list_slots_for_day`.
- `backend/app/ai/capabilities/planner.py` — new capabilities; recurrence on create/update; dayCalendar views.
- `backend/app/ai/capabilities/views.py` — register `planner.dayCalendar`.
- `backend/app/ai/capabilities/__init__.py` — register new capabilities.
- `backend/app/ai/capabilities/routing_keywords.py` — planner focus/repeat synonyms.
- `backend/alembic/versions/2026_09_16_slot_series.py` (new) — table + column + indexes.
- `backend/alembic/env.py` — import planner models.
- `backend/tests/test_planner_recurrence.py` (new)
- `backend/tests/test_planner_completion.py` (new)
- `backend/tests/test_planner_momentum.py` (new)
- `backend/tests/test_planner_capabilities_recurrence.py` (new)

**Tests:** occurrence math (daily/weekly/monthly + `count`/`until`), idempotent materialization, scope `this`/`following`/`all`, historical occurrences untouched, completion transitions + witness counts + milestone, momentum window + quiet week, capability registration/routing, undo paths.

**Verify:** `cd backend && uv run pytest tests/test_planner_*.py -q && uv run ruff check . && uv run ruff format .`

## Phase 2 — Frontend planner + momentum (Agent B)

**Depends on:** contract freeze only (can run alongside Phase 1).

**Files (sole owner):**

- `frontend/src/types/planner.ts` — recurrence, completion, momentum types.
- `frontend/src/api/planner.ts` — complete + momentum + recurrence params.
- `frontend/src/lib/recurrence.ts` (new) — cadence labels, validation, defaults.
- `frontend/src/hooks/useSlotForm.ts` — repeat state + validation + payload.
- `frontend/src/hooks/usePlannerSlots.ts` — complete mutation + recurrence mutations.
- `frontend/src/hooks/useMomentum.ts` (new).
- `frontend/src/components/planner/SlotFormFields.tsx` — Repeat row + editor trigger.
- `frontend/src/components/planner/RepeatEditor.tsx` (new) — cadence controls.
- `frontend/src/components/planner/RecurrenceScopeDialog.tsx` (new) — this/following/all.
- `frontend/src/components/planner/SlotEditor.tsx` / `ManualSlotPopover.tsx` — scope flow.
- `frontend/src/components/planner/GridBlock.tsx` — check circle, repeat chip, done styling.
- `frontend/src/pages/Planner.tsx` — completion wiring, scope handling.
- `frontend/src/pages/Progress.tsx` + a `ShowingUpCard` component — momentum.
- `frontend/src/__tests__/…` for recurrence lib + slot form + scope.

**Verify:** `cd frontend && npm run lint && npx tsc -b && npm test -- --run` (or the repo's test script).

## Phase 3 — Frontend day-calendar Pane (Agent C)

**Depends on:** Phase 1 (dayCalendar registered) and Phase 2 (types/hooks).

**Files (sole owner):**

- `frontend/src/viewComponents/DayCalendarPane.tsx` (new) — grid-only day calendar with local `DndContext`, resize, completion, focus pill.
- `frontend/src/viewComponents/index.ts` — register `planner.dayCalendar` only.
- `frontend/src/viewComponents/__tests__/DayCalendarPane.test.tsx` (new)
- Possibly `frontend/src/components/planner/PaneGridBlock.tsx` (new) if reuse of `GridBlock` is not clean.

**Verify:** `cd frontend && npm run lint && npx tsc -b && npm test -- --run`.

## Phase 4 — Integration and release (driver)

1. Run backend + frontend full checks and both linters.
2. Browser-verify at `localhost:5173` (fallback `127.0.0.1:5173`) from `/login` with `.env.test.local`: create a recurring slot, scope-edit, complete, check Progress, chat "show me today", drag/resize in the Pane, start/end focus from chat, plus an adjacent route.
3. Commit in scoped boundaries: (a) backend, (b) frontend planner/momentum, (c) frontend pane, (d) docs.
4. Push branch, inspect CI run, monitor deploy, fix from logs.

## Commit boundaries

- `feat(planner): recurring slot series with occurrence materialization`
- `feat(planner): slot completion and witness-first momentum`
- `feat(planner): day calendar pane and focus capabilities from chat`
- `docs(product): recurring slots + momentum spec, plan and mockup`

## Risks

| Risk | Mitigation |
|---|---|
| Materialization duplicates | Partial unique index `(series_id, starts_at)` + idempotent upsert. |
| Runaway series | 366-day cap per call + `materialized_through` watermark. |
| Scope edits corrupt history | Only future `planned` occurrences are mutated; test it. |
| Parallel agent file conflicts | Sole-owner file lists per phase; Phase 3 starts after Phase 2. |
| Pane DnD rule drift | §10 amendment + `CONTEXT.md` update. |
