# Server-Declared Cache Effects — Design

> Date: 2026-09-16
> Status: approved for implementation
> Mockup: `docs/product/mockups/2026-09-16-server-declared-cache-effects-mockup.html`
> Scope: frontend cache refresh after writes — planner slot create/delete, assistant/confirmation writes, and eventually every frontend-consumed mutation.

## 1. Product intent

A write from any surface — the Planner grid, the day-calendar Pane, the assistant, or a confirmation card — must leave every surface that reads the changed data showing the new state, without a manual refresh or a second action. Today a slot created via the API can be invisible until a later refetch, and a slot deleted through the assistant's confirmation never refreshes the day plan at all.

The root cause is not one missing call; it is that "what should refresh" is a client-side guess, disconnected from the write that made it stale. This design makes the **write declare its consequences** and the client apply them deterministically.

## 2. Problem statement

1. **Commit-after-response race.** `get_db` commits in its post-`yield` block, and FastAPI exits the request-scope dependency stack after the response is sent. `POST /api/planner/slots` and `PATCH /api/planner/slots/{id}` are the only two of nineteen planner write routes without an explicit commit, so the client's immediate refetch can read before the write is durable and clobber the optimistic block.
2. **Assistant/confirmation writes never refresh the day plan.** `approvePending` and `undoAction` invalidate only `["conversation"]`; the approve and undo routes drop their view references; the Pane returns early while an action is `pending`.
3. **Refresh is replicated and forgettable.** Forty-five hand-written `invalidateQueries` sites across twenty-two files, a `hasPlannerView` prefix heuristic, and eight query namespaces with no invalidation at all. Any new write path can silently omit its refresh.

## 3. Approach

### 3.1 The effect token

An effect names a resource that a write dirtied, optionally with an identity:

```
resource            e.g. tasks, fitness, goals
resource:identity   e.g. dayPlan:2026-09-16, momentum:2026-09-16
```

Resources: `dayPlan`, `momentum`, `tasks`, `goals`, `progress`, `fitness`, `suggestions`, `journal`, `conversation`, `health`, `wellbeing`, `notifications`, `gcal`, `settings`, `profile`, `learnings`, `guidelines`, `limitations`, `mental`.

The server never knows a query key; the client never guesses whether a resource changed. That boundary is the whole design.

### 3.2 Backend

- `app/core/effects.py` — a request-scoped `ContextVar` collector with `emit_effect(resource, identity=None)` and `drain_effects()`. Token format is `resource` or `resource:identity`.
- `EffectsMiddleware` — a **pure ASGI** middleware (not `BaseHTTPMiddleware`, which breaks contextvar propagation) that initializes the collector per request and injects `X-Data-Effects: <comma-separated tokens>` on successful, non-streaming responses. Registered in `app/main.py`. CORS gains `expose_headers=["X-Data-Effects"]` for the Chrome extension origin.
- Emissions live in the **service layer**, next to the write, so REST routes and Capabilities share one declaration. Planner emissions use the existing `_local_day`/`today` helpers.
- SSE `/turn` cannot use a header (the response line is already sent when the effects are known), so the generator drains the collector and emits one `data_changed` event before `done`.

### 3.3 Durability boundary

Every route whose response triggers a client refetch must `await db.commit()` before returning. The planner create/update routes get this immediately; each migrated domain adds it as it adopts effects. This is the rule that makes an immediate refetch safe.

### 3.4 Frontend

- `frontend/src/lib/effects.ts` — the resource &rarr; query-key registry and `applyEffects(queryClient, tokens)`. This is the single place that knows key topology.
- `frontend/src/api/client.ts` — a response interceptor reads `X-Data-Effects` and calls `applyEffects` on the singleton client, so ordinary API calls need no per-call wiring.
- `frontend/src/hooks/useConversation.ts` — collects tokens from `data_changed` events during `send` and applies them when the stream closes; `hasPlannerView`/`refreshDayPlan` are deleted.
- Optimistic updates stay. Effects only reconcile; they never replace the instant feedback of an optimistic write.

## 4. API / data / migration changes

- New response header `X-Data-Effects` (advisory; absent means "nothing declared", not "nothing changed").
- New SSE event type `data_changed` with `{ "effects": ["dayPlan:2026-09-16", "tasks"] }`.
- `approve`, `reject`, and `undo` responses gain the same treatment automatically via the header (no schema change).
- Planner write routes gain explicit commits (no schema change).
- No database migration. No new endpoints. No change to request payloads.

## 5. Validation and error handling

- Effects are only injected on 2xx responses; a 4xx/5xx carries none and the client's `onError` rollback is the only unwind.
- A rolled-back write discards the collector with the request context (and the existing `after_rollback` listener already clears `post_commit_callbacks`; the collector is request-scoped, so it cannot leak across requests).
- Unknown resource tokens are ignored by the client (forward compatibility).
- Redundant effects are harmless: `invalidateQueries` refetches active queries and marks the rest stale.

## 6. Non-goals

- Replacing React Query or moving to a server push/websocket data channel.
- Typed effects on every response schema (the header is deliberately schema-free).
- Optimistic updates becoming server-driven.
- Touching mobile/device/webhook endpoints that this SPA does not read.

## 7. Acceptance criteria

1. Creating a slot in the Planner shows it immediately and it survives the refetch (no disappear-then-reappear).
2. Deleting a slot through the assistant confirmation refreshes the day-calendar Pane without a manual refresh.
3. `POST /api/planner/slots` returns `X-Data-Effects` containing `dayPlan:<date>`; a 500 returns no effects.
4. `turn` emits a `data_changed` event whose tokens match the capabilities that wrote.
5. No component calls `invalidateQueries` for a resource it can obtain from the effects of its own write.
6. All writes remain `user_id`-scoped and go through the existing trust spine.

## 8. Consequences

The client's correctness now depends on the transport delivering effects. Unmigrated write paths keep their existing hand-written invalidation until they migrate, so no domain regresses mid-rollout. Adding a query for a new resource requires registering its keys in `effects.ts`, which is a smaller and more discoverable surface than remembering to invalidate at every call site.
