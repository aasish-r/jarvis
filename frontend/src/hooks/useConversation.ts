import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import {
  approvePendingAction,
  clearConversation,
  getConversation,
  invokeAction as invokeActionRequest,
  rejectPendingAction,
  streamTurn,
  undoAction as undoActionRequest,
} from "../api/conversation";
import type { ViewReference } from "../types/conversation";

export function useConversation() {
  const queryClient = useQueryClient();
  const { data: conversation = null, isLoading: loading } = useQuery({
    queryKey: ["conversation"],
    queryFn: getConversation,
  });

  const [pendingUser, setPendingUser] = useState<string | null>(null);
  const [streamingText, setStreamingText] = useState("");
  const [thinking, setThinking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isStreaming, setIsStreaming] = useState(false);
  const [liveViews, setLiveViews] = useState<ViewReference[]>([]);
  const [liveConfirmations, setLiveConfirmations] = useState<ViewReference[]>([]);
  const [activeView, setActiveView] = useState<ViewReference | null>(null);
  const persistedView = conversation?.messages
    .slice()
    .reverse()
    .find((message) => message.view_references?.length)?.view_references
    ?.at(-1) ?? null;
  const panelView = activeView ?? persistedView;

  const selectView = useCallback((view: ViewReference) => setActiveView(view), []);
  const closeView = useCallback(() => setActiveView(null), []);

  const refreshConversation = useCallback(
    () => queryClient.invalidateQueries({ queryKey: ["conversation"] }),
    [queryClient],
  );

  const approvePending = useCallback(
    async (pendingId: string) => {
      await approvePendingAction(pendingId);
      await refreshConversation();
    },
    [refreshConversation],
  );

  const rejectPending = useCallback(
    async (pendingId: string) => {
      await rejectPendingAction(pendingId);
      await refreshConversation();
    },
    [refreshConversation],
  );

  const undoAction = useCallback(
    async (actionId: string) => {
      await undoActionRequest(actionId);
      await refreshConversation();
    },
    [refreshConversation],
  );

  const invokeAction = useCallback(
    async (
      componentId: string,
      actionId: string,
      params: Record<string, unknown>,
    ) => {
      const result = await invokeActionRequest(componentId, actionId, params);
      // A destructive action returns the confirmation View Reference; open it
      // in the Side Panel. Writes come back with the persisted thread marker
      // after the refresh below.
      if (result.views?.length) {
        setActiveView(result.views[0]);
      }
      await refreshConversation();
      return result;
    },
    [refreshConversation],
  );

  const send = useCallback(
    async (message: string) => {
      setError(null);
      setPendingUser(message);
      setThinking(true);
      setStreamingText("");
      setLiveViews([]);
      setLiveConfirmations([]);
      setIsStreaming(true);
      try {
        await streamTurn(message, (event) => {
          if (event.type === "thinking") {
            setThinking(true);
          } else if (event.type === "token") {
            setThinking(false);
            setStreamingText((prev) => prev + event.text);
          } else if (event.type === "view") {
            setLiveViews((prev) => [...prev, event.view]);
            // Open the newest View Component in the side panel as it arrives.
            setActiveView(event.view);
          } else if (event.type === "confirmation") {
            setLiveConfirmations((prev) => [...prev, event.view]);
            setActiveView(event.view);
          } else if (event.type === "error") {
            setError(event.message);
          }
        });
      } catch (err) {
        setError(err instanceof Error ? err.message : "Something went wrong");
      } finally {
        // Refresh the transcript before clearing local streaming state, so the
        // streamed reply (and its persisted View References) stay visible until
        // the persisted messages land.
        await refreshConversation();
        setPendingUser(null);
        setStreamingText("");
        setThinking(false);
        setLiveViews([]);
        setLiveConfirmations([]);
        setIsStreaming(false);
      }
    },
    [refreshConversation],
  );

  const clear = useCallback(async () => {
    const fresh = await clearConversation();
    setActiveView(null);
    queryClient.setQueryData(["conversation"], fresh);
  }, [queryClient]);

  return {
    conversation,
    loading,
    pendingUser,
    streamingText,
    thinking,
    error,
    isStreaming,
    liveViews,
    liveConfirmations,
    activeView: panelView,
    selectView,
    closeView,
    send,
    clear,
    approvePending,
    rejectPending,
    undoAction,
    invokeAction,
  };
}
