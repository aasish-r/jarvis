import type { ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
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
  const location = useLocation();
  const navigate = useNavigate();

  /**
   * A destructive view write comes back staged, with the confirmation as the
   * new Panel Set. The Panel Set lives at `/` (a Workspace route shows the
   * Workspace instead), so a write staged from a Workspace — a goal card's
   * Delete — goes home to its confirm, the way a Money review and Clear do.
   */
  const invokeAction: typeof conversation.invokeAction = async (
    componentId,
    actionId,
    params,
  ) => {
    const result = await conversation.invokeAction(
      componentId,
      actionId,
      params,
    );
    if (
      result.status === "pending" &&
      result.views?.length &&
      location.pathname !== "/"
    ) {
      navigate("/");
    }
    return result;
  };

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
            invokeAction,
          }}
        >
          {children}
        </ViewActionsProvider>
      </BoardCoachProvider>
    </ConversationSpineContext.Provider>
  );
}
