# Task 4 Report: Frontend Learnings Page

## What I implemented

Implemented the frontend learnings surface in the requested worktree:

- added learnings API/domain types in `frontend/src/types/api.ts`
- added learnings API client in `frontend/src/api/learnings.ts`
- added a React Query hook in `frontend/src/hooks/useLearnings.ts`
- added the new page in `frontend/src/pages/Learnings.tsx`
- added the page test in `frontend/src/__tests__/pages/Learnings.test.tsx`
- wired the route in `frontend/src/App.tsx`
- wired the Reflect nav entry in `frontend/src/components/TopNav.tsx`

I also made the smallest blocker fixes outside the named brief files so the new `PageId` could compile and the route could behave correctly inside the existing shell:

- `frontend/src/components/AppShell.tsx`
- `frontend/src/components/CompanionRail.tsx`
- `frontend/src/lib/pages.ts`

Those changes only add the new `/learnings` page mapping and a minimal `learnings` page meta entry.

## TDD evidence

### 1. Added the failing test first

Created `frontend/src/__tests__/pages/Learnings.test.tsx` before the new page/module existed.

### 2. Verified the red state

The first focused test run initially failed because this worktree did not have frontend dependencies installed yet:

```bash
cd frontend && npm test -- --run src/__tests__/pages/Learnings.test.tsx
```

Observed environment blocker:

- `sh: vitest: command not found`

After installing the locked frontend dependencies in the worktree with `npm ci`, I reran the same focused test and got the expected product-level red failure:

```bash
cd frontend && npm test -- --run src/__tests__/pages/Learnings.test.tsx
```

Observed red result:

- `Failed to resolve import "../../pages/Learnings"`

That confirmed the test was genuinely ahead of the implementation.

### 3. Green and follow-up fix

After implementing the page and wiring, the focused test exposed one behavior mismatch:

- evidence rendered as one combined `date: summary` text node, while the test looked up the summary text directly

I adjusted the evidence row to keep the date visible but render the summary as its own text node. After that, the focused test passed.

## What I tested

Focused test from the brief:

```bash
cd frontend && npm test -- --run src/__tests__/pages/Learnings.test.tsx
```

Result:

- `1 passed`
- `2 tests passed`

Broader verification:

```bash
cd frontend && npm run typecheck
cd frontend && npm run lint
cd frontend && npm test -- --run src/__tests__/App.test.tsx src/__tests__/pages/Learnings.test.tsx
```

Results:

- `tsc -b` passed
- `eslint src/` passed
- `2 passed`, `3 tests passed`

## Files changed

- `frontend/src/types/api.ts`
- `frontend/src/api/learnings.ts`
- `frontend/src/hooks/useLearnings.ts`
- `frontend/src/pages/Learnings.tsx`
- `frontend/src/__tests__/pages/Learnings.test.tsx`
- `frontend/src/App.tsx`
- `frontend/src/components/TopNav.tsx`
- `frontend/src/components/AppShell.tsx`
- `frontend/src/components/CompanionRail.tsx`
- `frontend/src/lib/pages.ts`

## Self-review findings

- The page is compact and consistent with the existing Jarvis shell and typography.
- The selected-learning behavior now avoids the linted `setState`-inside-effect pattern by deriving the effective selection inside `useLearnings`.
- I kept `BellCard.tsx` untouched as requested.
- I did not add `@testing-library/user-event`; the brief's interaction test was implemented with `fireEvent` because that dependency is not present in this frontend package and editing `package.json` was outside the requested scope.

## Concerns

- The existing mobile nav pattern only links to the top-level verb destinations, so `Learnings` is accessible from the desktop Reflect dropdown and direct route wiring, but not as a separate mobile menu row. This is pre-existing behavior for other Reflect/Track/Plan subpages too, so I left it unchanged.
- I ran `npm ci` inside the worktree frontend to make local verification possible. That changed only local install state and is not part of the git diff.

## Commit(s) created

- Pending at report write time; commit created after final verification.
