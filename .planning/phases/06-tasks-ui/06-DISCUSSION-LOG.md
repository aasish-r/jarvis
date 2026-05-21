# Phase 6: Tasks UI (Board + List) - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-21
**Phase:** 06-tasks-ui
**Areas discussed:** Board view identity, List view design, Completion & filtering UX, Inline editing depth

---

## Board View Identity

| Option | Description | Selected |
|--------|-------------|----------|
| Replace it | Priority lanes (P1-P5) become THE board. Status changes via context actions. | |
| Three views | Keep both: Week + Priority Board + Status Board. Three tabs. | ✓ |
| Priority board only, status as filter | Priority lanes are the board. Status filter dropdown within each lane. | |

**User's choice:** Three views initially selected.

**Follow-up: Priority board necessity**

| Option | Description | Selected |
|--------|-------------|----------|
| Change priority only | Drag between P lanes = priority change | |
| Change priority + auto-confirm | Drag also confirms pending_review tasks | |
| No drag in priority board | Read-only grouping for scanning | |

**User's response:** "Wait do we need priority board to be shown to users? Can't we just show higher priority items at the top in all columns?"

**Follow-up: How to interact with priority**

| Option | Description | Selected |
|--------|-------------|----------|
| Sort signal only | Higher priority floats to top. No separate priority-lane view. | ✓ |
| Priority board for triage sessions | Occasional use for re-bucketing. Third tab. | |
| Priority as first-class grouping | P1/P2/P3 buckets, drag between them regularly. | |

**User's choice:** Sort signal only
**Notes:** User's mental model is that priority influences ordering, not that it's a kanban dimension. This collapses the "three views" answer — back to two views (Week + Board) with priority-dominant sort.

---

## List View Design

| Option | Description | Selected |
|--------|-------------|----------|
| Bulk triage / cleanup | See ALL tasks, sort by due date, find stale ones. Dense rows. | |
| Alternative daily view | Flat table alternative to week view, same time range. | |
| Search / find specific task | Primarily for locating tasks by title/goal. | |

**User's response:** "I don't want list view. Is it needed for backend planning?"

**Follow-up: Drop TASKS-02?**

| Option | Description | Selected |
|--------|-------------|----------|
| Drop entirely | Remove TASKS-02 from Phase 6 scope. | ✓ |
| Minimal list (future tab) | Simple sortable table, minimal effort. | |

**User's choice:** Drop entirely
**Notes:** Confirmed list view is not architecturally necessary for any downstream phase (9, 10, 11). Pure UI convenience, user doesn't want it.

---

## Completion & Filtering UX

**Completion animation:**

| Option | Description | Selected |
|--------|-------------|----------|
| Fade + stay in place | Opacity-50 + strikethrough, stays put. | |
| Animate to bottom | Slides to bottom of day section with fade. | ✓ (week) |
| Instant move to Done column | Board: animate to Done. Week: stay with strikethrough. | ✓ (board) |

**User's choice:** Combination — animate to bottom in week view, animate to Done column in board view.

**Filter placement:**

| Option | Description | Selected |
|--------|-------------|----------|
| Filter bar above content | Horizontal bar with status + goal dropdowns. Sticky. | |
| Inline toggles per view | Each view has its own filter style. | |
| Minimal: just status toggle | Single 'Show completed' toggle. | |

**User's response:** "What are goal filters and why are they needed?"
**Explanation provided:** Goal filter = scope tasks to a specific goal. Uses existing `goal_id` on Task model.

**Follow-up: Status toggle vs goal filter**

| Option | Description | Selected |
|--------|-------------|----------|
| Status toggle only | Just 'Show completed'. Goal filtering deferred. | |
| Both status + goal | Full TASKS-07 requirement now. | |

**User's choice:** "Add goal filter. Toggle filter is not needed."
**Notes:** Goal filter yes, status toggle no. Completion animation handles visibility of done tasks naturally.

---

## Inline Editing Depth

**Edit interaction model:**

| Option | Description | Selected |
|--------|-------------|----------|
| Click-to-edit on card | Click title/badges on card itself to edit in place. | |
| Quick-edit panel (slide-out) | Panel slides in from right. Not a modal. | |
| Keep the modal, make it faster | Existing modal is fine, just improve it. | |

**User's response:** "Inline edits are already there. Add the missing ones like goal edit etc in the modal experience."

**Follow-up: Field editing style in modal**

| Option | Description | Selected |
|--------|-------------|----------|
| Click-to-edit fields | Display text -> click -> input appears. One at a time. | ✓ |
| Always-editable form | Modal opens with all fields as inputs. Busier. | |
| Edit mode toggle | View mode -> click Edit -> all fields become inputs. | |

**User's choice:** Click-to-edit fields

**Task creation path:**

| Option | Description | Selected |
|--------|-------------|----------|
| Enhance QuickAddModal | Add goal-link and due-date. Modal is primary creation. | ✓ |
| Inline input with expandable fields | Tab/+ to expand more fields without modal. | |
| Keep both as-is, just add goal-link | Minimal change to QuickAddModal. | |

**User's choice:** Enhance QuickAddModal

---

## Claude's Discretion

- Animation library choice (CSS transitions vs. framer-motion vs. dnd-kit built-in)
- Exact animation timing/easing for completion slide
- Goal dropdown default state (show "All goals" vs. show when selected)
- Detail modal field layout grid arrangement
- Whether to migrate `useBoardTasks` to React Query for consistency

## Deferred Ideas

- TASKS-02 (list view with sortable columns) — user doesn't want it
- Priority-lane board — priority is sort signal, not visual grouping
- Status filter toggle — completion animation handles visibility
- Search/find task — defer to future phase
- Bulk actions — defer

---

*Phase: 06-tasks-ui*
*Discussion completed: 2026-05-21*
