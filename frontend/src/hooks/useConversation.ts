import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo, useState } from "react";
import {
  approvePendingAction,
  clearConversation,
  getConversation,
  invokeAction as invokeActionRequest,
  rejectPendingAction,
  seedSessionResolution,
  streamTurn,
  undoAction as undoActionRequest,
} from "../api/conversation";
import type { ViewReference } from "../types/conversation";

/**
 * Idle Panel Set seam. When the Side Panel is idle it renders the re-surfaced
 * Companion Rail Widgets that already have View Component parity. Full rail
 * parity is deferred to a later ticket, so this is intentionally empty for now;
 * the Side Panel falls back to its empty prompt when both the Panel Set and
 * this list are empty.
 */
const IDLE_VIEWS: ViewReference[] = [];

/** Ordered, deduped by component id — a Panel Set holds at most one of each. */
function dedupeByComponent(views: ViewReference[]): ViewReference[] {
  const seen = new Set<string>();
  return views.filter((view) => {
    if (seen.has(view.component_id)) return false;
    seen.add(view.component_id);
    return true;
  });
}

/** A planner view reads the day plan, so emitting one means the cache is stale. */
function hasPlannerView(views: ViewReference[]): boolean {
  return views.some((view) => view.component_id.startsWith("planner."));
}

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
  const [livePanelSet, setLivePanelSet] = useState<ViewReference[] | null>(null);
  const [liveConfirmations, setLiveConfirmations] = useState<ViewReference[]>([]);

  // Reload rebuilds the Panel Set from the most recent assistant turn that
  // rendered views — every view it emitted, in order, not just the last one.
  const persistedPanelSet = useMemo(() => {
    const lastViewTurn = conversation?.messages
      .slice()
      .reverse()
      .find(
        (message) =>
          message.role === "assistant" &&
          (message.view_references?.length ?? 0) > 0,
      );
    return dedupeByComponent(lastViewTurn?.view_references ?? []);
  }, [conversation]);

  // `livePanelSet` is null until a turn replaces the Panel Set; otherwise a
  // text-only turn would blank a reloaded Panel Set instead of retaining it.
  const panelSet = livePanelSet ?? persistedPanelSet;

  const refreshConversation = useCallback(
    () => queryClient.invalidateQueries({ queryKey: ["conversation"] }),
    [queryClient],
  );

  // A planner view is rendered from the day-plan query, so a write that
  // surfaces one must invalidate it or the pane shows stale blocks (e.g. a
  // focus session that was just started).
  const refreshDayPlan = useCallback(
    (views: ViewReference[] | undefined) => {
      if (!views || !hasPlannerView(views)) return Promise.resolve();
      return queryClient.invalidateQueries({ queryKey: ["dayPlan"] });
    },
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
      // A destructive action returns the confirmation View Reference; replace
      // the Panel Set with it, mirroring a streamed confirmation. Writes come
      // back with the persisted thread marker after the refresh below.
      if (result.views?.length) {
        setLivePanelSet(dedupeByComponent(result.views));
      }
      await refreshConversation();
      await refreshDayPlan(result.views);
      return result;
    },
    [refreshConversation, refreshDayPlan],
  );

  const send = useCallback(
    async (message: string) => {
      setError(null);
      setPendingUser(message);
      setThinking(true);
      setStreamingText("");
      setLiveConfirmations([]);
      setIsStreaming(true);
      // The Panel Set is replaced once the first view of this turn arrives;
      // a turn that emits none leaves the current set untouched.
      const turnViews: ViewReference[] = [];
      try {
        await streamTurn(message, (event) => {
          if (event.type === "thinking") {
            setThinking(true);
          } else if (event.type === "token") {
            setThinking(false);
            setStreamingText((prev) => prev + event.text);
          } else if (event.type === "view") {
            turnViews.push(event.view);
            setLivePanelSet(dedupeByComponent(turnViews));
          } else if (event.type === "confirmation") {
            setLiveConfirmations((prev) => [...prev, event.view]);
            setLivePanelSet([event.view]);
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
        await refreshDayPlan(turnViews);
        setPendingUser(null);
        setStreamingText("");
        setThinking(false);
        setLiveConfirmations([]);
        setIsStreaming(false);
      }
    },
    [refreshConversation, refreshDayPlan],
  );

  const clear = useCallback(async () => {
    const fresh = await clearConversation();
    setLivePanelSet(null);
    queryClient.setQueryData(["conversation"], fresh);
  }, [queryClient]);

  // A session notification is a conversation starter: seed the assistant turn
  // that renders the session-resolution Pane, then surface it immediately.
  const startSessionResolution = useCallback(
    async (slotId: string) => {
      const result = await seedSessionResolution(slotId);
      if (result.views?.length) {
        setLivePanelSet(dedupeByComponent(result.views));
      }
      await refreshConversation();
      await refreshDayPlan(result.views);
      return result;
    },
    [refreshConversation, refreshDayPlan],
  );

  return {
    conversation,
    loading,
    pendingUser,
    streamingText,
    thinking,
    error,
    isStreaming,
    liveConfirmations,
    panelSet,
    idleViews: IDLE_VIEWS,
    send,
    clear,
    startSessionResolution,
    approvePending,
    rejectPending,
    undoAction,
    invokeAction,
  };
}
