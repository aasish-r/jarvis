import { useMemo, type ReactNode } from "react";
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

  // A destructive view write comes back staged; the hook puts its confirmation
  // in the Conversation, wherever the owner is, so there is nothing to route.
  const invokeAction = conversation.invokeAction;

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
    panelSet,
    paneSeq,
    unsavedConfirmations,
    awaitingApproval,
    send,
    clear,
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
      panelSet,
      paneSeq,
      unsavedConfirmations,
      awaitingApproval,
      send,
      clear,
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
      panelSet,
      paneSeq,
      unsavedConfirmations,
      awaitingApproval,
      send,
      clear,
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
