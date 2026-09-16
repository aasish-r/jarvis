# Server-Declared Cache Effects — Implementation Plan

> Date: 2026-09-16
> Spec: `docs/product/specs/2026-09-16-server-declared-cache-effects-design.md`
> Mockup: `docs/product/mockups/2026-09-16-server-declared-cache-effects-mockup.html`
> Branch: `feat/server-declared-cache-effects`

## Commit boundaries

Each numbered section is one commit.

### 1. `fix(planner): commit slot create/update before responding`

- `backend/app/domains/planner/router.py` — `await db.commit()` in `create_slot_route` and `update_slot_route` before `_slot_out`.
- `backend/tests/domains/test_planner_slot_crud.py` — regression test using `await db.rollback()` + a fresh `test_session()` to prove durability (mirrors `test_fitness_errors_extraction.py:45-75`).

### 2. `fix(conversation): return views from approve/undo and refresh the day plan`

- `backend/app/domains/conversation/router.py` — include `views` in the approve and undo responses.
- `frontend/src/api/conversation.ts` — carry `views` on `PendingActionResolution`.
- `frontend/src/hooks/useConversation.ts` — `approvePending`/`undoAction` refresh the day plan when the response carries a planner view.
- `frontend/src/viewComponents/DayCalendarPane.tsx` — refresh after a pending delete is confirmed.
- Tests: `frontend/src/__tests__/hooks/useConversation.test.tsx`.

### 3. `feat(core): collect request-scoped data effects and emit X-Data-Effects`

- `backend/app/core/effects.py` (new) — collector + `emit_effect`/`drain_effects`.
- `backend/app/core/effects_middleware.py` (new) — pure-ASGI middleware.
- `backend/app/main.py` — register middleware; CORS `expose_headers`.
- Tests: `backend/tests/test_effects.py` (collector unit; middleware ASGI header; 500 has none; streaming excluded).

### 4. `feat(frontend): apply server-declared effects to the query cache`

- `frontend/src/lib/effects.ts` (new) — resource &rarr; query keys registry, `applyEffects`.
- `frontend/src/api/client.ts` — response interceptor.
- `frontend/src/types/conversation.ts`, `frontend/src/api/conversation.ts` — `data_changed` event.
- `frontend/src/hooks/useConversation.ts` — collect/apply stream effects; remove `hasPlannerView`/`refreshDayPlan`.
- Tests: `frontend/src/__tests__/lib/effects.test.ts`, `useConversation.test.tsx`.

### 5. `refactor(planner): declare cache effects from planner writes`

- `backend/app/domains/planner/service.py` — emit `dayPlan:<date>`, `momentum:<date>`, `tasks` at each write.
- `frontend/src/hooks/usePlannerSlots.ts`, `useFocusSession.ts`, `useAiPlan.ts`, `pages/Planner.tsx`, `viewComponents/DayCalendarPane.tsx` — drop hand-written day-plan invalidations (keep optimistic writes).
- Tests: backend effects assertions; frontend hook tests adjusted.

### 6..N `refactor(<domain>): declare cache effects`

Waves, each deleting the hand-written invalidations it replaces and adding explicit commits:

1. `tasks` (fixes the never-invalidated `["backlog"]`/`["weekTasks"]`/`["openTasks"]`/`["insights"]` gap).
2. `goals` + `progress` (fixes the un-invalidated `["goals"]`).
3. `fitness` + `nutrition`.
4. `suggestions` + `journal` (fixes un-invalidated journal keys).
5. `health`.
6. `wellbeing` + `gcal` + `notifications` + `settings`.
7. `mental`.
8. `learnings` + `guidelines` + `limitations`.

### Last. `docs: record server-declared cache effects`

- `docs/adr/0005-server-declared-cache-effects.md`.
- Update this spec's status and `CONTEXT.md` if any term is added.

## Dependencies

- Phase 4 depends on phase 3 (transport).
- Phases 5..N depend on phase 4.
- Phase 1 and 2 are independent and can land first.

## Tests and checks

```bash
cd backend && uv run ruff check . && uv run ruff format .
cd backend && uv run pytest -q -n auto --dist loadscope
cd frontend && npm run lint && npm run typecheck
cd frontend && npm test -- --run
```

Focused backend runs:

```bash
cd backend && uv run pytest tests/domains/test_planner_slot_crud.py tests/test_effects.py -v
```

## Browser checks

With `.env.test.local` credentials at `localhost:5173`:

1. Planner: create a slot from the rail drag; it appears immediately and stays after the refetch settles.
2. Planner: delete a slot; it disappears and does not return after refetch.
3. Assistant: ask the assistant to delete a slot; confirm in the panel; the day-calendar Pane updates without a manual refresh.
4. Adjacent route: open Tasks, confirm no console/network errors from the interceptor.
5. Empty and populated day states; desktop and narrow width.

## Risks and mitigations

- **Transport dependency.** Removing hand-written invalidation before a domain migrates would strand that domain. Mitigation: migrate one domain per commit and leave existing invalidations in place until its wave.
- **Contextvar propagation.** `BaseHTTPMiddleware` runs downstream in a separate task and loses contextvars. Mitigation: pure-ASGI middleware, covered by a test that asserts the header on a real request.
- **Streaming.** A header cannot be added after the response line. Mitigation: SSE uses `data_changed`; middleware skips `text/event-stream`.
- **Test harness.** `override_get_db` bypasses the real middleware and shares a session. Mitigation: middleware tested directly with an ASGI client; durability tested with a fresh session.
