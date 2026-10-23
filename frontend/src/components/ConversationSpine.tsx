import type { ReactNode } from "react";
import { useConversation } from "../hooks/useConversation";
import { ViewActionsProvider } from "../viewComponents";
import { BoardCoachProvider } from "./BoardCoachContext";
import { ConversationSpineContext } from "./useConversationSpine";

export function ConversationSpineProvider({
  children,
}: {
  children: ReactNode;
}) {
  const conversation = useConversation();

  return (
    <ConversationSpineContext.Provider value={conversation}>
      {/*
        The ephemeral board-coach channel wraps both the Conversation and the
        Side Panel, so the board's ambient line can render in the transcript
        and reply as a normal turn without ever being persisted.
      */}
      <BoardCoachProvider onSend={conversation.send}>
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
      </BoardCoachProvider>
    </ConversationSpineContext.Provider>
  );
}
