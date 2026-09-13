# Conversation UI regression recovery

## Status

**In progress — diagnosis and delivery plan complete; implementation has not started.**

## Intent

Keep the conversation-first shell while restoring the established workspace experience: workspaces own the available right-zone area; the Assistant is optional rather than consuming planner-critical space; and unrelated health logging surfaces do not appear as new UI.

## Confirmed regressions and decisions

| Report | Cause | Decision |
| --- | --- | --- |
| Journal and Wholistic Health appear constrained | `SidePanel` makes the route `Outlet` a non-growing flex child | Give the workspace wrapper `flex-1 min-w-0`; retain page-owned spacing. |
| Weight, activity, and meals show separate capture boxes | Conversation Pane action metadata renders three inline forms added by the new Fitness workspace | Keep the existing single `FitnessCaptureBox`; remove inline Pane forms and their view-action metadata. |
| Mental has a Mood section | `dd6b2ca` added `mental.mood` to the route | Remove it; retain the established Mental focus dashboard. |
| Sleep is a new app section | `dd6b2ca` added a route and navigation item | Remove the route and navigation surface only. Preserve stored data and backend endpoints. |
| Planner calendar is cramped/clipped | Fixed 240px + 260px rails and viewport height run inside a narrower right zone | Hide secondary rails at the right-zone breakpoint and make the planner use inherited height. |
| Tasks is a different product/UI | `9e3a573` replaced Week/filter UI with a new List/Board/Backlog/Today workspace | Restore the prior Week + Board default and filters, keeping only conversation-compatible DnD plumbing. |

## Non-goals

- No schema, migration, data, API, or capability-invocation changes.
- No new health/sleep/mood feature design.
- No changes to planner time-grid sizing or slot behavior.
- No global workspace padding: the planner needs edge-to-edge space while individual pages control their own density.

## Acceptance criteria

- Journal and Wholistic Health fill their available workspace width without altering their content model.
- Fitness has one free-text capture surface, not domain-specific Pane text inputs.
- Mental has no Mood section; Sleep is absent from navigation and routing.
- At desktop widths, Planner retains a usable time grid when the conversation is expanded; it has no outer-height clipping or document-level overflow caused by nested viewport heights.
- Tasks opens the prior Week experience with its goal/life-area filtering and preserves Board and task DnD behavior.
