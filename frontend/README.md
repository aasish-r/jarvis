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

## The shell: top bar, rail, running-focus chip

`components/AppShell.tsx` composes the page. Three pieces own the chrome:

- **`TopNav`**: the Home icon first (`aria-label="Home"`, `aria-current="page"`
  on `/`), the `VERBS` nav (a verb with `items: []` has no caret), the
  running-focus chip, the bell and the one account menu
  (`components/AccountMenu.tsx`: Settings, separator, Log out; the mobile
  hamburger reuses `AccountMenuItems`). Settings and the Conversation toggle are
  not top-bar buttons.
- **The Conversation rail**: one boolean, `railOpen`, owned by `hooks/useRail.ts`
  and remembered in `localStorage` on the desktop layout. The chevron in the
  Conversation header collapses it to the 56px slim rail; Ctrl+. toggles it
  anywhere (`useRailShortcut`). Below `md` it is a Drawer opened from the
  hamburger's "Jarvis" item (not remembered). The Conversation stays mounted
  while collapsed, so the draft survives.
- **`RunningFocusChip`**: on every route, reads today's running focus block from
  the `GET /planner/day` query (`useDayPlan`). Finish runs the one
  `finish_focus` action on `planner.dayCalendar`, then sets the shared
  `SlotFollowUpContext` and goes to `/planner`, where the finished-slot editor
  and check-in (`useSlotCompletion`) pick it up. No page body carries a second
  Finish.

The Conversation context is split: `useConversationSpine()` is the stable slice
(transcript, Panel Set, writes) and `useConversationStream()` carries the
per-token fields (`streamingText`, `pendingUser`, `thinking`, `error`,
`isStreaming`), so a streamed token re-renders the transcript, not the shell.
`send` resolves `true`/`false`; the composer restores the draft on `false`.

## Home and surfaces

`pages/Home.tsx` is `/`, mounted by the shell (`AppShell`'s `SidePanel`), not by a route. Screen 1 is Today (`components/home/TodayScreen.tsx`: one `ui/TaskRow` list from `useWhiteboard` + `useWhiteboardActions`, the add line, the right column). Further screens come only from `UserSettings.surfaces.home`, read and written through `hooks/useSurface.ts`: `useSurface("home" | "health")` returns `{ screens, add, remove, has }`, and `add`/`remove` save optimistically and toast with Undo. `components/AddToSurfaceButton.tsx` is the Pane-header button (`surface="home"`; Health passes `"health"`). Which views may be added is `lib/surfaces.ts` (`ADDABLE_VIEW_IDS`, kept in step with the backend allowlist); screens swipe in `components/home/ScreenTrack.tsx` (CSS scroll-snap, dots, arrow keys).

A Pane covers Home until the Home icon is pressed; the shell then leaves it behind a chip "Jarvis is showing: X ›" (`paneSeq` from `useConversation` tells a new Pane from a parked one). A reply that came with a view carries a reference chip in the rail (`AssistantConversation`) that reopens it. A destructive action's confirmation is not a Pane: it renders inline in the transcript on every route and in the phone Drawer (`ConfirmationCard`), a new one opens a collapsed rail, and a waiting one marks the collapsed rail with an attention dot (`awaitingApproval`).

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
