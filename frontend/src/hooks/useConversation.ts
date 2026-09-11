import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import {
  clearConversation,
  getConversation,
  streamTurn,
} from "../api/conversation";
import type { ViewReference } from "../types/api";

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
  const [activeView, setActiveView] = useState<ViewReference | null>(null);

  const selectView = useCallback((view: ViewReference) => setActiveView(view), []);
  const closeView = useCallback(() => setActiveView(null), []);

  const send = useCallback(
    async (message: string) => {
      setError(null);
      setPendingUser(message);
      setThinking(true);
      setStreamingText("");
      setLiveViews([]);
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
        await queryClient.invalidateQueries({ queryKey: ["conversation"] });
        setPendingUser(null);
        setStreamingText("");
        setThinking(false);
        setLiveViews([]);
        setIsStreaming(false);
      }
    },
    [queryClient],
  );

  const clear = useCallback(async () => {
    const fresh = await clearConversation();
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
    activeView,
    selectView,
    closeView,
    send,
    clear,
  };
}
