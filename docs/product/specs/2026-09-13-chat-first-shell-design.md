# Chat-first shell — Design

_Handoff for the chat-first redesign. Source map: [#36](https://github.com/aasish-r/jarvis/issues/36). Prototype: branch `prototype/chat-first-shell`._

## Intent

Make the Conversation the product's primary surface. The user talks to the Assistant; answers and actions render in a persistent right zone (the **Side Panel**), which is entirely assistant-curated. TopNav is kept for capability discovery, and module pages decompose into View Components. The Companion Rail is retired once its Widgets reach View Component parity.

## Vocabulary

Defined in `CONTEXT.md`: **Conversation**, **Assistant**, **Capability**, **View Component**, **Panel Set**, **Side Panel** (with **Pane** and **Workspace** forms), **Widget**, **Companion Rail**, **Limitation**. `View Reference` was removed — it is no longer user-facing.

## User flow

1. The app opens at `/` with the Conversation on the left and the idle **Panel Set** (re-surfaced rail Widgets) on the right.
2. The user asks something. The turn's Capabilities emit View References; the Panel Set is **replaced** by them. A text-only turn leaves the panel as-is.
3. The user goes deeper by asking again — there is no drill-down, no back stack, and no per-message view chips inside the Pane.
4. Simple nav targets open as a **Pane**; complex ones open as a **Workspace** and the Conversation auto-collapses to a 56px icon rail (re-expandable).
5. Actions (complete task, log weight, …) run inline in the Pane; destructive actions confirm **in the Side Panel**; Pane writes leave a quiet undo marker in the thread.

## The shell

- **Zones.** Conversation (left) + Side Panel (right) on desktop. Both persist; the Conversation narrows, never dismisses.
- **Pane vs Workspace.** One registry, each View Component declares `form: pane | workspace | both`. Routes resolve to registered workspace-form components.
- **TopNav.** Retained as the discoverability surface. Its existing `<Link>`s keep working; clicking a module opens it in the right zone.
- **URL and history.** The URL tracks the Workspace: `/` = Conversation + Panel Set; `/planner`, `/goals`, … are Workspace deep-links. History is **zone-scoped** — the Conversation is never in it. Nav **and** chat open Workspaces through the URL, so Back closes what just opened. Pane sets are ephemeral.
- **Collapse.** Opening a Workspace auto-collapses the Conversation to a 56px icon rail; below the desktop breakpoint, one zone at a time. The TopNav "Jarvis" toggle becomes the collapse control.
- **Status:** provisional — the product shape is still settling.

## Panel Set protocol

- Composition = the turn's emitted View References, in order. No dedicated curation model step; the Assistant composes by choosing Capabilities and widening with `view.show`.
- Replacement: a turn emitting ≥1 view replaces the Panel Set; a turn emitting none retains it. Explicit clear resets to idle.
- No set history, no pinning, no chips. Idle = the re-surfaced rail Widgets.
- Reload rebuilds the last Panel Set from the most recent assistant turn that rendered views.

## Actions and Capabilities

- A Pane action invokes the named Capability through the trust spine (`write` auto-applies + records undo; `destructive` stages a `PendingAction`).
- Each View Component declares an explicit **action allowlist** (action id → Capability name + param mapping) in the registry; the endpoint validates params against the Capability's `input_schema` before running. Components stay presentational.
- Destructive confirmations render in the Side Panel (reuse `ConfirmationCard`). Writes leave a quiet `✓ … · Undo` marker in the thread via the existing action-to-message linkage.
- Inline = single-step, low-risk writes + reads. Multi-step/structured edits, DnD, and broad-context edits escalate to a Workspace.

## Catalog

- **Today** stays the Conversation host; only its Widgets decompose.
- Fitness and Mental Health decompose into **section View Components**; their Workspaces are compositions of those sections.
- The no-drill-down rule applies to the **Pane** only; a Workspace may carry internal detail (Progress keeps its calendar + day-detail inside the Workspace and also exposes `progress.dayDetail` as a Pane View Component).
- **Session resolution** becomes a conversation starter: the `/planner/sessions/:blockId` route is deleted; the notification seeds an assistant turn and renders `planner.sessionResolution` in the Pane, reusing the `focus_checkin` + `slot_id` FCM payload. Android's native check-in is unaffected.
- **Settings** stays a Workspace for now; decomposition deferred. OAuth/integration panels and the visit-brief print artifact stay outside the Side Panel.

## Coverage waves

Writes ship in every wave.
1. Shell + already-capable modules: Goals, Guidelines, Tasks, Planner, Fitness, Nutrition, Sleep, Mental.
2. Capture-critical (new Capabilities): Journal, Progress, Limitations list.
3. Health (riskiest — no Capability exists): WholeHealth, HealthAccess, VisitBrief.
4. Learnings + Settings views.

Until a module's wave lands, it stays a Workspace at its existing route.

## Companion Rail retirement

Phases: **(1)** `yesterday`, `open_goals`, `streak`, `week_question`, `cheat_budget`, `fitness_milestones`, `task_backlog_peek`; **(2)** `open_loops`, `patterns`, `body_today`, `momentum`, `jarvis_notices`, `wellbeing_today`; **(3, deferred)** `related_entry`, `jarvis_memory`.

The rail deletes once Phase 1 + Phase 2 survivors have View Component parity, the idle Panel Set renders, and per-page widget config is gone. `task_patterns` is dropped; `task_backlog_peek` is already covered by `tasks.backlog`; `jarvis_notices` stays self-fetching. Delete `WIDGET_CATALOG.compatiblePages` and `PAGE_META.supportedWidgets`/`defaultRailWidgets` with the rail.

## Drag and drop

Workspace-owned. `DndContext` + `DragOverlay` move out of `AppShell` into the Planner and Tasks Workspaces; the global `tasksPageStore`/`plannerPageStore` are deleted in favour of a Workspace-scoped context. Cross-Workspace drag is deferred.

**Amendment (2026-09-16):** the "DnD is Workspace-only — a component in a Pane shows no drag affordances" rule is dropped. A Pane may mount its own lightweight `DndContext`; the chat-invoked day-calendar Pane supports block move/resize. See `2026-09-16-recurring-slots-momentum-design.md` §10.

## Prototype

- Branch `prototype/chat-first-shell` (pushed). Primary source for the visual model.
- `frontend/src/pages/PrototypeShell.tsx` + dev-only route in `frontend/src/App.tsx` (`/prototype/shell?variant=C`).
- Run: `cd frontend && nvm use && npm run dev`. Variant C is the chosen direction; the flow includes goals, journal, planner, and the session-resolution check-in.
- Built from real `frontend/src/ui` primitives and tokens (`frontend/src/ui/README.md` is lint-enforced).

## Implementation seams

- **Shell**: `frontend/src/components/AppShell.tsx` (Conversation + right zone), `TopNav.tsx` (toggle), `AssistantConversation.tsx` (moves to the spine; drop chips and inline confirmations), `hooks/useConversation.ts` (Panel Set replacement), `components/ViewPanel.tsx` (Pane host).
- **Registry**: `frontend/src/viewComponents/registry.ts` (+ `form`, + action allowlist); `backend/app/ai/capabilities/views.py` (`ViewComponentSpec` + `form` + allowlist) and `capabilities/__init__.py`.
- **Actions**: new generic capability-invocation endpoint on the conversation router; `backend/app/ai/trust.py` unchanged; `domains/assistant_actions` reused for undo.
- **Removals**: `components/CompanionRail.tsx`, `widgets/registry.ts` per-page config, `lib/pages.ts` widget config, `stores/tasksPageStore.ts`, `stores/plannerPageStore.ts`, `AppShell` DnD, the `/planner/sessions/:blockId` route.

## Deferred / out of scope

- Destructive→write+undo trust rethink ([#47](https://github.com/aasish-r/jarvis/issues/47)) and Settings decomposition ([#48](https://github.com/aasish-r/jarvis/issues/48)).
- Android native surfaces stay native; this design covers web.
- Drag/drop inside the Pane; cross-Workspace drag.
- Panel Set history / pinning; proactive unprompted surfacing; auto-miss correction.
- `related_entry` / `jarvis_memory` widgets; free-form generative UI (ADR-0001 stands); Telegram retirement.

## References

- Map: [#36](https://github.com/aasish-r/jarvis/issues/36) — Decisions so far and open tickets.
- ADRs: 0001 (Conversation primary, fixed registry), 0002 (single orchestrator), 0003 (hand-rolled loop), 0004 (conversation bypasses extraction).
