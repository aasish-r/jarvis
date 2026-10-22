import type { ReactNode } from "react";
import { useConversation } from "../hooks/useConversation";
import { ViewActionsProvider } from "../viewComponents";
import { ConversationSpineContext } from "./useConversationSpine";

export function ConversationSpineProvider({
  children,
}: {
  children: ReactNode;
}) {
  const conversation = useConversation();

  return (
    <ConversationSpineContext.Provider value={conversation}>
      <ViewActionsProvider
        value={{
          approvePending: conversation.approvePending,
          rejectPending: conversation.rejectPending,
          undoAction: conversation.undoAction,
          invokeAction: conversation.invokeAction,
        }}
      >
        {children}
      </ViewActionsProvider>
    </ConversationSpineContext.Provider>
  );
}
