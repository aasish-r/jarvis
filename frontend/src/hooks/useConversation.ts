import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo, useState } from "react";
import {
  approvePendingAction,
  clearConversation,
  getConversation,
  invokeAction as invokeActionRequest,
  rejectPendingAction,
  seedMoneyReview,
  seedSuggestionReview,
  streamTurn,
  undoAction as undoActionRequest,
} from "../api/conversation";
import { applyEffects } from "../lib/effects";
import { queryKeys } from "../lib/queryKeys";
import type { ViewReference } from "../types/conversation";

/** Ordered, deduped by component id — a Panel Set holds at most one of each. */
const CONFIRMATION_ID = "assistant.confirmation";

function isConfirmation(view: ViewReference): boolean {
  return view.component_id === CONFIRMATION_ID;
}

function pendingIdOf(view: ViewReference): string | null {
  const id = view.params.pending_action_id;
  return typeof id === "string" && id ? id : null;
}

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
  const [livePanelSet, setLivePanelSetState] = useState<ViewReference[] | null>(
    null,
  );
  // Confirmations staged this session that no saved message carries yet: a
  // card's destructive action (`/actions/invoke` saves no message) and a turn
  // still streaming. A confirmation is a question in the Conversation, so it is
  // never part of the Panel Set.
  const [liveConfirmations, setLiveConfirmations] = useState<ViewReference[]>(
    [],
  );
  const addLiveConfirmations = useCallback((views: ViewReference[]) => {
    const fresh = views.filter(isConfirmation);
    if (fresh.length === 0) return;
    setLiveConfirmations((current) => [
      ...current,
      ...fresh.filter(
        (view) =>
          !current.some((other) => pendingIdOf(other) === pendingIdOf(view)),
      ),
    ]);
  }, []);
  const dropLiveConfirmation = useCallback((pendingId: string) => {
    setLiveConfirmations((current) =>
      current.filter((view) => pendingIdOf(view) !== pendingId),
    );
  }, []);
  // Counts every time Jarvis puts views in the Pane (a turn, a confirmation, a
  // reference chip). Home uses it to know a Pane is new and should cover the
  // home screens again after the owner pressed Home.
  const [paneSeq, setPaneSeq] = useState(0);
  const setLivePanelSet = useCallback((views: ViewReference[] | null) => {
    setLivePanelSetState(views);
    if (views && views.length > 0) setPaneSeq((seq) => seq + 1);
  }, []);

  // Reload rebuilds the Panel Set from the most recent assistant turn that
  // rendered views — every view it emitted, in order, not just the last one.
  const persistedPanelSet = useMemo(() => {
    const lastViewTurn = conversation?.messages
      .slice()
      .reverse()
      .find(
        (message) =>
          message.role === "assistant" &&
          (message.view_references ?? []).some((view) => !isConfirmation(view)),
      );
    return dedupeByComponent(
      (lastViewTurn?.view_references ?? []).filter(
        (view) => !isConfirmation(view),
      ),
    );
  }, [conversation]);

  // `livePanelSet` is null until a turn replaces the Panel Set; otherwise a
  // text-only turn would blank a reloaded Panel Set instead of retaining it.
  const panelSet = livePanelSet ?? persistedPanelSet;

  // Staged confirmations the transcript does not carry yet, and how many
  // confirmations (saved or not) still wait on the owner.
  const { unsavedConfirmations, awaitingApproval } = useMemo(() => {
    const saved = new Set<string>();
    let pending = 0;
    for (const message of conversation?.messages ?? []) {
      for (const view of message.view_references ?? []) {
        if (!isConfirmation(view)) continue;
        const id = pendingIdOf(view);
        if (id) saved.add(id);
        if (view.params.status === "pending") pending += 1;
      }
    }
    const unsaved = liveConfirmations.filter((view) => {
      const id = pendingIdOf(view);
      return id !== null && !saved.has(id);
    });
    return {
      unsavedConfirmations: unsaved,
      awaitingApproval: pending + unsaved.length,
    };
  }, [conversation, liveConfirmations]);

  const refreshConversation = useCallback(
    () => queryClient.invalidateQueries({ queryKey: queryKeys.conversation() }),
    [queryClient],
  );

  const approvePending = useCallback(
    async (pendingId: string) => {
      await approvePendingAction(pendingId);
      dropLiveConfirmation(pendingId);
      await refreshConversation();
    },
    [dropLiveConfirmation, refreshConversation],
  );

  const rejectPending = useCallback(
    async (pendingId: string) => {
      await rejectPendingAction(pendingId);
      dropLiveConfirmation(pendingId);
      await refreshConversation();
    },
    [dropLiveConfirmation, refreshConversation],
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
      // A destructive action returns the confirmation View Reference: it is
      // asked in the Conversation, like a streamed one. Other views replace the
      // Panel Set. Writes come back with the persisted thread marker after the
      // refresh below. Any resource effects ride the X-Data-Effects header via
      // the api client.
      if (result.views?.length) {
        addLiveConfirmations(result.views);
        const shown = result.views.filter((view) => !isConfirmation(view));
        if (shown.length > 0) setLivePanelSet(dedupeByComponent(shown));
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
    [addLiveConfirmations, refreshConversation, setLivePanelSet],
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
            addLiveConfirmations([event.view]);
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
          setIsStreaming(false);
        }
      }
      return succeeded;
    },
    [addLiveConfirmations, queryClient, refreshConversation, setLivePanelSet],
  );

  const clear = useCallback(async () => {
    const fresh = await clearConversation();
    setLivePanelSet(null);
    setLiveConfirmations([]);
    queryClient.setQueryData(queryKeys.conversation(), fresh);
  }, [queryClient, setLivePanelSet]);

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
    [refreshConversation, setLivePanelSet],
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
    [refreshConversation, setLivePanelSet],
  );

  // A tap on a Conversation marker opens its subject in the Side Panel: the
  // given views replace the Panel Set, the Conversation stays where it is.
  const openInPane = useCallback(
    (views: ViewReference[]) => {
      setLivePanelSet(dedupeByComponent(views));
    },
    [setLivePanelSet],
  );

  return {
    conversation,
    loading,
    pendingUser,
    streamingText,
    thinking,
    error,
    isStreaming,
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
  };
}
