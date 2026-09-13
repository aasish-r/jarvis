# Conversation spine + persistent Side Panel — Plan

## 1. Shell and route placement

- Update `frontend/src/components/AppShell.tsx` so the Conversation and right zone persist for every protected route.
- Render route `Outlet` in the Side Panel workspace area; retain idle/view behavior at `/`.
- Auto-collapse the Conversation when a non-root workspace route opens; preserve a 56px expandable rail.

## 2. Conversation and confirmation placement

- Update `frontend/src/components/AssistantConversation.tsx` to render text/action undo markers only.
- Reuse `frontend/src/components/ViewPanel.tsx` and `frontend/src/viewComponents/ConfirmationCard.tsx` in the Side Panel; remove its close affordance.
- Make the shell consume the existing `useConversation` state rather than creating a second panel/action store.

## 3. Tests and checks

- Update focused AppShell, Today, AssistantConversation, useConversation, and ConfirmationCard tests for route persistence, 56px collapse, no inline chips/confirmations, and Side Panel approval/rejection.
- Run affected frontend tests, `npm run lint`, `npm run typecheck`, and `npm run build` using Node 20.20.2.
- Browser-check authenticated `/`, `/tasks`, and `/planner` in desktop/mobile states, including idle/view/confirmation states and console/network errors.

## Commit boundary

One frontend-only commit containing the shell change and its tests. Documentation remains separate until implementation is approved.
