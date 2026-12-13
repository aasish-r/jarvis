import { useMemo, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useConversation } from "../hooks/useConversation";
import { ViewActionsProvider } from "../viewComponents";
import { BoardCoachProvider } from "./BoardCoachContext";
import {
  ConversationSpineContext,
  ConversationStreamContext,
  type ConversationSpine,
} from "./useConversationSpine";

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
  const invokeConversationAction = conversation.invokeAction;
  const pathname = location.pathname;
  const invokeAction = useMemo<typeof conversation.invokeAction>(
    () => async (componentId, actionId, params) => {
      const result = await invokeConversationAction(
        componentId,
        actionId,
        params,
      );
      if (
        result.status === "pending" &&
        result.views?.length &&
        pathname !== "/"
      ) {
        navigate("/");
      }
      return result;
    },
    [invokeConversationAction, pathname, navigate],
  );

  // Split the per-token fields from the rest, so a streamed token re-renders
  // the transcript only, not the shell, the Side Panel or the bell.
  const { pendingUser, streamingText, thinking, error, isStreaming } =
    conversation;
  const stream = useMemo(
    () => ({ pendingUser, streamingText, thinking, error, isStreaming }),
    [pendingUser, streamingText, thinking, error, isStreaming],
  );
  const {
    conversation: transcript,
    loading,
    liveConfirmations,
    panelSet,
    idleViews,
    send,
    clear,
    startSessionResolution,
    startSuggestionReview,
    startMoneyReview,
    openInPane,
    approvePending,
    rejectPending,
    undoAction,
  } = conversation;
  const spine = useMemo<ConversationSpine>(
    () => ({
      conversation: transcript,
      loading,
      liveConfirmations,
      panelSet,
      idleViews,
      send,
      clear,
      startSessionResolution,
      startSuggestionReview,
      startMoneyReview,
      openInPane,
      approvePending,
      rejectPending,
      undoAction,
      invokeAction,
    }),
    [
      transcript,
      loading,
      liveConfirmations,
      panelSet,
      idleViews,
      send,
      clear,
      startSessionResolution,
      startSuggestionReview,
      startMoneyReview,
      openInPane,
      approvePending,
      rejectPending,
      undoAction,
      invokeAction,
    ],
  );
  const viewActions = useMemo(
    () => ({ approvePending, rejectPending, undoAction, invokeAction }),
    [approvePending, rejectPending, undoAction, invokeAction],
  );

  return (
    <ConversationSpineContext.Provider value={spine}>
      <ConversationStreamContext.Provider value={stream}>
        {/*
        The ephemeral board-coach channel wraps both the Conversation and the
        Side Panel, so the board's ambient line can render in the transcript
        and reply as a normal turn without ever being persisted.
      */}
        <BoardCoachProvider onSend={conversation.send}>
          <ViewActionsProvider value={viewActions}>
            {children}
          </ViewActionsProvider>
        </BoardCoachProvider>
      </ConversationStreamContext.Provider>
    </ConversationSpineContext.Provider>
  );
}
