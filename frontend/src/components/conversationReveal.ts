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
