# Server-declared cache effects

Write endpoints declare the resources they made stale — as `resource` or `resource:identity` tokens collected per request — and surface them to the client, which maps each resource to the query keys it owns. We chose this over the previous client-side heuristic (a `planner.` component-id prefix check plus forty-five hand-written `invalidateQueries` calls) because refresh was replicated far from the write that caused it, so any new write path could silently omit it and an immediate refetch could race the commit. The server knows what changed; the client owns cache topology; neither guesses about the other. Every route whose response triggers a refetch now commits before responding. Revisit only if a single write surface no longer needs to inform more than one cache.

## Amendment (2026-09-20)

Typed query keys in `frontend/src/lib/queryKeys.ts` are now the single source of truth for the shape of every React Query key. It provides one factory per resource in `lib/effects.ts`, so an effect token and the keys it invalidates can no longer drift apart. `effects.ts` and call sites consume these factories instead of hand-writing key literals.
