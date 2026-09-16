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

**Effect**:
A declaration attached to a write naming the resources it made stale (for example `dayPlan:2026-09-16` or `tasks`), so every surface that reads them can reconcile. The write declares consequences; the client owns which query keys each resource covers.
_Avoid_: Event, signal, notification (reserve those for the notification channel).

**View Component**:
A frontend UI module the assistant can surface in a Conversation to render an answer, such as a weight-trend chart or a health-issue list. It opens in the Side Panel by default.
_Avoid_: Widget (reserve for the existing rail aggregations), component.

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
An existing read-only aggregation shown in the Companion Rail. A candidate to be re-surfaced as a View Component.
_Avoid_: View Component (that is the general concept; a Widget is one existing kind of it).

**Companion Rail**:
The existing right-hand stack of read-only Widgets. Being superseded by the Conversation as the product's primary surface.
_Avoid_: Rail (when it could be confused with the Conversation).
