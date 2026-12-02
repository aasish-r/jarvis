import { createContext, useContext } from "react";

/**
 * Makes the Conversation visible (expands the rail, opens the mobile Drawer).
 * The shell provides it; a workspace that seeds a review into the Conversation
 * — the Money feed opening a "Needs a look" row — calls it, the same way the
 * bell does through its `onOpenConversation` prop. Outside the shell it is a
 * no-op.
 */
export const ConversationRevealContext = createContext<() => void>(() => {});

export function useRevealConversation(): () => void {
  return useContext(ConversationRevealContext);
}

/**
 * Makes the Side Panel visible after something opens in it from the
 * Conversation (#556: "Saved under …" opens the memory in the Pane). On the
 * phone home the Conversation is a Drawer over the Pane, so this closes it;
 * elsewhere the Pane already sits beside the Conversation. Outside the shell it
 * is a no-op.
 */
export const PaneRevealContext = createContext<() => void>(() => {});

export function useRevealPane(): () => void {
  return useContext(PaneRevealContext);
}
