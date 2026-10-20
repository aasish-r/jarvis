# Jarvis

Jarvis is a personal life-management product. Its primary interface is a conversation with an assistant that can both answer questions and perform actions across every product module.

## Language

**Conversation**:
The persistent thread of user turns and assistant turns that forms the primary interface to Jarvis, and the entry point to the product.
_Avoid_: Chat, chat log, thread (when you mean the product surface).

**Assistant**:
The single agent that holds the Conversation and executes Capabilities on the user's behalf.
_Avoid_: Bot, orchestrator, worker.

**Capability**:
A discrete action or query the Assistant can perform on the user's behalf, spanning one or more product modules.
_Avoid_: Tool, function, action (reserve "Tool" for the implementation mechanism).

**Coaching Signal**:
A deterministic observation about the user's recorded behavior — a missed block, a due promise, a busy journal week — produced by a read and stated with its sample size and one question. The coach decides how to say a signal, never whether it is true; at most one is raised per turn and a cooldown/suppression keeps it quiet afterwards. The framework lives in `backend/app/domains/coaching/` (#173); the notification channel and the tasks insights endpoint are not signals.
_Avoid_: Alert, push, insight (reserve "insight" for `GET /api/tasks/insights`).

**Commitment**:
One promise the user made about the future, stored in their own words with its origin (conversation, journal, slot series or scheduled task), an optional typed ref, a due date and a separate check-back date, and a status (`open` / `kept` / `moved` / `dropped`). Every terminal status carries a reason except `kept`; a committed promise is resolved explicitly, never left to lapse. Domain: `backend/app/domains/coaching/` (#176); the Assistant captures it through `coaching.commit`/`coaching.resolve` or deterministic turn capture.
_Avoid_: Promise (fine in prose, but the stored object is a Commitment), task, goal.

**Effect**:
A declaration attached to a write naming the resources it made stale (for example `dayPlan:2026-09-16` or `tasks`), so every surface that reads them can reconcile. The write declares consequences through one typed seam (`EffectResource` + `write_effect`); the client owns which query keys each resource covers.
_Avoid_: Event, signal, notification (reserve those for the notification channel).

**Clock**:
The user-local time seam (`backend/app/core/time.py`): `today`, `now`, `day_bounds`, and `week_bounds` resolve the user's timezone, and `CapabilityContext` carries an optional `today` so a turn can stay consistent across a local midnight. Data is never bucketed by server-local `date.today()` or UTC midnight.
_Avoid_: Server time, UTC date.

**View Component**:
A frontend UI module the assistant can surface in a Conversation to render an answer, such as a weight-trend chart or a health-issue list. It opens in the Side Panel by default.
_Avoid_: Widget (reserve for the backend rail aggregations), component.

**View Component Host**:
The single seam (`frontend/src/viewComponents/ViewComponentHost.tsx`) that resolves a View Component id and renders it in either Side Panel form. It injects the component id, its action allowlist, and — in the Workspace form only — the optional Workspace affordances, while `useViewActionInvoker` owns the shared busy/pending/result action state.
_Avoid_: Renderer, wrapper, container.

**Side Panel**:
The persistent zone beside the Conversation where the Assistant renders the View Components relevant to the current line of thought. It has two forms: the **Pane** (narrow) and the **Workspace** (expanded). The user does not navigate within it; to go deeper they ask again, which replaces the Panel Set.
_Avoid_: Drawer, canvas, panel stack.

**Pane**:
The narrow form of the Side Panel. Holds the Panel Set. A Pane is not a dead view: it may be interactive, including drag and resize (the day-calendar Pane is), while deep navigation still belongs to the Conversation.
_Avoid_: Sidebar, drawer.

**Workspace**:
The expanded form of the Side Panel, used for surfaces that need room (the Planner grid, the Tasks board). When a Workspace is open the Conversation collapses to a slim rail but is never dismissed.
_Avoid_: Page, full-screen view.

**Panel Set**:
The set of View Components the Assistant currently shows in the Side Panel for the current line of thought. A turn that renders any View Component replaces it; a turn that renders none leaves it in place.
_Avoid_: Focus, view set, results (Focus collides with focus sessions).

**Limitation**:
A distinct user intent the assistant could not fulfil because no Capability matched. Similar Limitations are auto-merged and counted by frequency to signal demand.
_Avoid_: Error, bug, failure.

**Widget**:
A read-only backend aggregation registered in `app/widgets/registry.py` (one `WidgetDef` per route). The Companion Rail that once displayed them is deleted; a Widget is a candidate to be re-surfaced as a View Component.
_Avoid_: View Component (that is the general concept; a Widget is one existing kind of it).

**Companion Rail**:
The former right-hand stack of read-only Widgets, deleted in the refactor (ADR-0017) and replaced by the Conversation as the product's primary surface. Read-only aggregations now arrive as View Components.
_Avoid_: Rail (when it could be confused with the Conversation).

**Task Filter**:
The one declarative task predicate — status, priority, life area, goal, due/created/scheduled windows, free text, or an explicit set of task ids — consumed by every task read and by bulk writes. The same value the Assistant fills as tool arguments and that natural-language search parses a sentence into.
_Avoid_: Query, criteria, view (a Filter is one value; a view is a rendering of it).

**Soft delete**:
Removing a task by stamping `deleted_at` rather than deleting the row, so it leaves every read but stays restorable until purge. The Conversation's undo and the Trash are the recovery paths.
_Avoid_: Archive (that is a status the user chooses, as with guidelines), hard delete.

**Trash**:
The set of soft-deleted tasks. Not a page: it is reached by undoing the action that deleted them.
_Avoid_: Bin, recycle.

**Bulk action**:
A Capability that applies one operation — delete, complete, update, reschedule, defer — to every task matching a Task Filter. A destructive bulk action stages a single confirmation carrying the match count and criteria; a non-destructive one auto-applies and is undoable as a batch.
_Avoid_: Batch, mass update, bulk job.

**Natural-language search**:
The filter-bar mode that turns a typed sentence into a Task Filter, so ordinary language and the Assistant's tool arguments produce the same narrowing.
_Avoid_: AI search, semantic search (it is not embedding retrieval).

**Note**:
The generic capture primitive: a titled piece of free text with an optional link, living in exactly one Note List and carrying any number of Tags. A saved recipe or article is a Note.
_Avoid_: Idea, entry, item, bookmark.

**Note List**:
The single home a Note belongs to: a named container of Notes, with a description and links to tasks. A Note cannot be unfiled and cannot belong to more than one.
_Avoid_: Folder, notebook, collection, category, plain "List".

**Tag**:
A free-form label on a Note, used for grouping and — by convention only — for state such as `tried` or `good`. There is no reserved namespace and no typed status field; the Assistant reuses an existing Tag when intent matches and otherwise creates one.
_Avoid_: Label, category, status, field.
