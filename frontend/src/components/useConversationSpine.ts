import { createContext, useContext } from "react";
import { useConversation } from "../hooks/useConversation";

export type ConversationState = ReturnType<typeof useConversation>;

export const ConversationSpineContext = createContext<ConversationState | null>(
  null,
);

export function useConversationSpine(): ConversationState {
  const conversation = useContext(ConversationSpineContext);
  if (!conversation) {
    throw new Error(
      "useConversationSpine must be used within ConversationSpineProvider",
    );
  }
  return conversation;
}
