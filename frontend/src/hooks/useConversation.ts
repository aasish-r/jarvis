import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo, useState } from "react";
import {
  approvePendingAction,
  clearConversation,
  getConversation,
  invokeAction as invokeActionRequest,
  rejectPendingAction,
  seedMoneyReview,
  seedSessionResolution,
  seedSuggestionReview,
  streamTurn,
  undoAction as undoActionRequest,
} from "../api/conversation";
import { applyEffects } from "../lib/effects";
import { queryKeys } from "../lib/queryKeys";
import type { ViewReference } from "../types/conversation";

/**
 * Idle Panel Set seam. When the Side Panel is idle on `/` it renders the warm
 * paper board (#219). A turn's views replace it; when the Panel Set is empty
 * (fresh conversation) this is what renders. The board self-fetches its read,
 * so the reference carries no params.
 */
const IDLE_VIEWS: ViewReference[] = [
  {
    component_id: "tasks.whiteboard",
    title: "Whiteboard",
    params: {},
  },
];

/** Ordered, deduped by component id — a Panel Set holds at most one of each. */
function dedupeByComponent(views: ViewReference[]): ViewReference[] {
  const seen = new Set<string>();
  return views.filter((view) => {
    if (seen.has(view.component_id)) return false;
    seen.add(view.component_id);
    return true;
  });
}

export function useConversation() {
  const queryClient = useQueryClient();
  const { data: conversation = null, isLoading: loading } = useQuery({
    queryKey: queryKeys.conversation(),
    queryFn: getConversation,
  });

  const [pendingUser, setPendingUser] = useState<string | null>(null);
  const [streamingText, setStreamingText] = useState("");
  const [thinking, setThinking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isStreaming, setIsStreaming] = useState(false);
  const [livePanelSet, setLivePanelSet] = useState<ViewReference[] | null>(
    null,
  );
  const [liveConfirmations, setLiveConfirmations] = useState<ViewReference[]>(
    [],
  );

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
    () => queryClient.invalidateQueries({ queryKey: queryKeys.conversation() }),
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
      // back with the persisted thread marker after the refresh below. Any
      // resource effects ride the X-Data-Effects header via the api client.
      if (result.views?.length) {
        setLivePanelSet(dedupeByComponent(result.views));
      }
      // An ambient board write returns the trust action id for its toast's
      // Undo but appends no assistant message (`message_id` stays null), so
      // there is no Conversation change to refresh. Non-ambient writes return
      // both and still refresh.
      const ambient = Boolean(result.action_id) && !result.message_id;
      if (!ambient) {
        await refreshConversation();
      }
      return result;
    },
    [refreshConversation],
  );

  const send = useCallback(
    async (message: string): Promise<boolean> => {
      // Resolves true when the turn ran to the end, false when it failed (the
      // stream threw or the server sent an error event), so the caller can put
      // the typed message back.
      let succeeded = true;
      setError(null);
      setPendingUser(message);
      setThinking(true);
      setStreamingText("");
      setLiveConfirmations([]);
      setIsStreaming(true);
      // The Panel Set is replaced once the first view of this turn arrives;
      // a turn that emits none leaves the current set untouched.
      const turnViews: ViewReference[] = [];
      const turnEffects: string[] = [];
      try {
        await streamTurn(message, (event) => {
          if (event.type === "thinking") {
            setThinking(true);
          } else if (event.type === "token") {
            setThinking(false);
            setStreamingText((prev) => prev + event.text);
          } else if (event.type === "reset") {
            // The server retracted the streamed reply and is re-answering.
            setStreamingText("");
          } else if (event.type === "view") {
            turnViews.push(event.view);
            setLivePanelSet(dedupeByComponent(turnViews));
          } else if (event.type === "confirmation") {
            setLiveConfirmations((prev) => [...prev, event.view]);
            setLivePanelSet([event.view]);
          } else if (event.type === "data_changed") {
            turnEffects.push(...event.effects);
          } else if (event.type === "error") {
            succeeded = false;
            setError(event.message);
          }
        });
      } catch (err) {
        succeeded = false;
        setError(err instanceof Error ? err.message : "Something went wrong");
      } finally {
        try {
          // Refresh the transcript before clearing local streaming state, so
          // the streamed reply (and its persisted View References) stay
          // visible until the persisted messages land. A streamed turn cannot
          // carry a response header, so its declared effects arrive as an
          // event.
          await refreshConversation();
          await applyEffects(queryClient, turnEffects);
        } catch {
          // A failed refresh must never leave the Conversation streaming.
        } finally {
          setPendingUser(null);
          setStreamingText("");
          setThinking(false);
          setLiveConfirmations([]);
          setIsStreaming(false);
        }
      }
      return succeeded;
    },
    [queryClient, refreshConversation],
  );

  const clear = useCallback(async () => {
    const fresh = await clearConversation();
    setLivePanelSet(null);
    queryClient.setQueryData(queryKeys.conversation(), fresh);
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
      return result;
    },
    [refreshConversation],
  );

  // A bell suggestion is a conversation starter: seed the assistant turn that
  // renders the suggestions.review Pane, then surface it immediately. The pane
  // carries a snapshot, so the review survives a reload and a later turn that
  // renders no view.
  const startSuggestionReview = useCallback(
    async (suggestionId: string) => {
      const result = await seedSuggestionReview(suggestionId);
      if (result.views?.length) {
        setLivePanelSet(dedupeByComponent(result.views));
      }
      await refreshConversation();
      return result;
    },
    [refreshConversation],
  );

  // A Money "Needs a look" row opens the same review a bell Money item does:
  // seed the `finance.review` Pane and surface it.
  const startMoneyReview = useCallback(
    async (transactionId: string) => {
      const result = await seedMoneyReview(transactionId);
      if (result.views?.length) {
        setLivePanelSet(dedupeByComponent(result.views));
      }
      await refreshConversation();
      return result;
    },
    [refreshConversation],
  );

  // A tap on a Conversation marker opens its subject in the Side Panel: the
  // given views replace the Panel Set, the Conversation stays where it is.
  const openInPane = useCallback((views: ViewReference[]) => {
    setLivePanelSet(dedupeByComponent(views));
  }, []);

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
    startSuggestionReview,
    startMoneyReview,
    openInPane,
    approvePending,
    rejectPending,
    undoAction,
    invokeAction,
  };
}
