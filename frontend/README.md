# Frontend

React + TypeScript + Vite single-page app. The Assistant conversation is the
primary interface; the route pages are the secondary workspaces it drives.

This file is the layer map. Read it before adding code so you put a file in the
right layer instead of guessing.

## Layers (`frontend/src/`)

| Layer | Purpose |
| --- | --- |
| `pages/` | Route screens, one component per URL, wired in `App.tsx`. |
| `viewComponents/` | Components the Assistant renders from structured output, plus `registry.ts` (id → component) and the per-component action allowlist. |
| `components/` | Shared feature components composed from `ui/` primitives and domain hooks. |
| `ui/` | **Design-system primitives** — the only place styling lives. See [`frontend/src/ui/README.md`](src/ui/README.md). |
| `hooks/` | Feature and data hooks (React Query queries/mutations, page state). |
| `api/` | API client modules, one per domain (e.g. `goals.ts`). |
| `types/` | TypeScript types, one module per domain (e.g. `goals.ts`). |
| `contexts/` | React context providers for cross-tree state. |
| `lib/` | Framework-free helpers and pure utilities (dates, formatting, query keys, SSE). |

Also present: `stores/` (small client stores, e.g. `proposalStore.ts`),
`__tests__/` (shared test suites), `assets/`, and the entry points `main.tsx`
and `App.tsx`.

## Notes render once

`/notes` and the `notes.list` Pane draw note cards from the **one** renderer,
[`src/components/NotesView.tsx`](src/components/NotesView.tsx), with the one
editor in [`src/components/NoteEditor.tsx`](src/components/NoteEditor.tsx).
`viewComponents/NoteListView.tsx` is only the payload adapter: it passes the
affordances its host injects (the Pane injects none, so that surface renders
read-only). Add note-facing behaviour to the shared renderer/editor, never to a
host — the two surfaces must not fork again.

## Money renders once

Money follows the same rule. The `finance.trends` Pane
(`viewComponents/FinanceTrendsView.tsx`) renders
`components/finance/SpendingTrendsCard.tsx`, built from the shared chart
renderers in `src/components/charts/` (`MonthlySpendingChart`,
`SpendingByHeadList`, shaped by `spendingTrends.ts`). The Money page mounts the same card above its feed and drives it with the feed's filter (Head, tag and type, over the last 6 or 12 months): the chart is the feed's filter over time, and tapping a bar moves the month stepper. The `finance.overview`
Pane and the Money page's "Available" line share one itemised breakdown,
`AvailableBreakdown` in `components/finance/AvailableCard.tsx`. Adding a
transaction (`TransactionModal`) and correcting one (`TransactionDrawer`) render the
same `TransactionFields`. Add behaviour to the shared renderer, never to one
host.

## Where to put a new file

- **New route screen** → `frontend/src/pages/<Name>.tsx`, then add a `<Route>`
  in `frontend/src/App.tsx`. Pages import data via `hooks/` and `api/`, and UI
  via `ui/` and `components/`.
- **New shared feature component** → `frontend/src/components/<Name>.tsx`. Use
  it when more than one page needs the same feature UI.
- **New design-system primitive** → `frontend/src/ui/<Name>.tsx`, exported from
  `frontend/src/ui/index.ts` (with a test in `frontend/src/__tests__/`).
- **New API call or type** → add to the matching per-domain module in
  `frontend/src/api/<domain>.ts` and `frontend/src/types/<domain>.ts`. `api/`
  and `types/` are one module per domain.

## Design-system primitives live in `ui/`, not `components/ui/`

Design-system primitives live in **`frontend/src/ui/`** and nowhere else. There
is **no** `components/ui/` directory — do not create one, and do not drop
primitives into `components/`. `components/` holds feature components that are
built *from* primitives.

Every new component, button, input, chip, and overlay must be built from the
primitives documented in [`frontend/src/ui/README.md`](src/ui/README.md).
`npm run lint` enforces the design system across all of `frontend/src` via
`design-system/no-off-system-utilities`.

## Commands

| Task | Command |
| --- | --- |
| Dev server | `npm run dev` |
| Tests | `npm test -- --run` |
| Lint + typecheck | `npm run lint && npm run typecheck` |
| Format | `npm run format` |
