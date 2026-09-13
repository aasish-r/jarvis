# Conversation spine + persistent Side Panel — Design

Implements [#49](https://github.com/aasish-r/jarvis/issues/49) from the approved chat-first shell direction.

## Intent

Conversation is present across authenticated routes. The right zone is a persistent Side Panel for assistant views and route workspaces; it is not a modal and has no dismiss action. The existing TopNav remains discovery/navigation, and its Jarvis control collapses—not hides—the Conversation.

## User flow

1. `/` opens Conversation plus the idle Side Panel.
2. An assistant response with views replaces the current panel set; a text-only response retains it.
3. A destructive pending action renders its existing confirmation card in the Side Panel. Approval/rejection stays available while the user talks.
4. TopNav navigation opens the route in the right zone. On desktop, it collapses Conversation to its 56px rail; the rail expands through its Jarvis button or TopNav.
5. On mobile, the existing single-zone layout is retained; no new modal is introduced.

## Scope

- Make `AppShell` own the persistent Conversation and Side Panel for every protected route.
- Remove view-reference chips and inline confirmation rendering from `AssistantConversation`.
- Reuse `ViewPanel`, `ConfirmationCard`, `useConversation`, and `ConversationSpine`; do not add an action layer.
- Reduce `Today` to a Conversation host: its former page content does not compete with the shell.

## Non-goals

- View-component registry forms/action allowlists and generic capability invocation.
- Companion Rail retirement, idle Widget parity, panel-set persistence/reload reconstruction.
- Workspace-scoped DnD, `/planner/sessions/:blockId` removal, or mobile redesign.

## Behavior and validation

- Conversation state is mounted once beneath `AppShell`, so it survives route changes.
- A panel has no close button. Clearing an assistant view returns to the idle panel.
- A pending destructive confirmation renders only in the Side Panel and calls the existing approve/reject handlers.
- Desktop collapse width is 56px; Conversation is never unmounted solely because it is collapsed.
- Existing protected-route/auth behavior and URL navigation are unchanged.

## Acceptance checks

- Visit `/`, `/tasks`, and `/planner`: the same conversation remains visible or in its rail across navigation.
- Expand/collapse with TopNav and rail control; confirm width/state behavior.
- Trigger a view and a destructive confirmation: neither appears in transcript; confirmation works from the Side Panel.
- Check desktop and mobile layouts, console/network errors, and idle/populated panel states.
