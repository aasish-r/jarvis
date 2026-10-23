import { useCallback, useEffect, useRef, useState } from "react";
import {
  dismissBoardCoach,
  observeBoardCoach,
  type BoardCoachTrigger,
  type BoardLearningCard,
  type BoardObservation,
  type BoardObserveResponse,
  type BoardSuggestion,
} from "../api/coaching";
import { useOptionalBoardCoachChannel } from "../components/BoardCoachContext";
import type { BoardCard, WhiteboardRead } from "../types/whiteboard";
import { useToast } from "../ui";
import { useViewActions } from "../viewComponents/ViewActionsContext";
import type { ViewComponentAction } from "../viewComponents/registry";

/** `task_stale` thresholds, mirrored client-side only to pick the trigger. */
const STALE_CARRIED_DAYS = 14;
const STALE_DEFERRED_COUNT = 3;
/** "A third work card in TODAY" is the overcommitted shape (#218). */
const OVERCOMMITTED_WORK_CARDS = 3;

export interface UseBoardCoachOptions {
  board: WhiteboardRead | null;
  /** The View Component id + allowlist, so an accepted suggestion is capture. */
  componentId?: string;
  actions?: Record<string, ViewComponentAction>;
}

/**
 * The coach margin's state machine. `observe` runs once on board open and once
 * per qualifying gesture in a session — a `fired` set guards duplicates and
 * nothing here runs on a timer. Every fact and line comes from the server; the
 * client never invents coach copy.
 */
export interface BoardCoachState {
  observation: BoardObservation | null;
  ambientLine: string | null;
  suggestions: BoardSuggestion[];
  learningCard: BoardLearningCard | null;
  more: boolean;
  /** The suggestion whose capture is in flight, if any. */
  acceptingSuggestionId: string | null;
  dismiss(): Promise<void>;
  dismissAmbient(): void;
  replyInChat(line: string): Promise<void>;
  acceptSuggestion(suggestion: BoardSuggestion): Promise<void>;
  /** Capture wired later: the board has no add-note surface yet. */
  notifyCardAdded(): void;
  notifyCrossedOff(): void;
  notifyPulledToToday(card: BoardCard, todayCards?: BoardCard[]): void;
  notifyOvercommitted(todayCards: BoardCard[]): void;
}

/** Keep the last non-empty answer for each surface; a later null never erases. */
function merge(
  previous: BoardObserveResponse | null,
  next: BoardObserveResponse,
): BoardObserveResponse {
  return {
    observation: next.observation ?? previous?.observation ?? null,
    ambient_line: next.ambient_line ?? previous?.ambient_line ?? null,
    suggestions: next.suggestions.length
      ? next.suggestions
      : (previous?.suggestions ?? []),
    learning_card: next.learning_card ?? previous?.learning_card ?? null,
    more: next.more || Boolean(previous?.more),
  };
}

function isStale(card: BoardCard): boolean {
  return (
    card.carried_days >= STALE_CARRIED_DAYS ||
    card.deferred_count >= STALE_DEFERRED_COUNT
  );
}

export function useBoardCoach({
  board,
  componentId,
  actions,
}: UseBoardCoachOptions): BoardCoachState {
  const viewActions = useViewActions();
  const toast = useToast();
  const channel = useOptionalBoardCoachChannel();
  const [result, setResult] = useState<BoardObserveResponse | null>(null);
  const [acceptingSuggestionId, setAcceptingSuggestionId] = useState<
    string | null
  >(null);
  const fired = useRef<Set<BoardCoachTrigger>>(new Set());
  const alive = useRef(true);
  const inFlight = useRef<AbortController | null>(null);
  // The channel's identity changes whenever its ambient line does. Keep it in
  // a ref so `observe` stays stable and the once-on-open read never re-fires.
  const channelRef = useRef(channel);
  useEffect(() => {
    channelRef.current = channel;
  }, [channel]);
  // The margin rides the shell's ephemeral channel; without it (a static Pane
  // preview or a unit-rendered board) there is no coach surface to fill.
  const enabled = channel !== null;

  useEffect(() => {
    // Re-arm on (StrictMode) remount; a real unmount stops late responses.
    alive.current = true;
    return () => {
      alive.current = false;
      inFlight.current?.abort();
    };
  }, []);

  const boardDate = board?.date;
  const observe = useCallback(
    async (trigger: BoardCoachTrigger) => {
      const currentChannel = channelRef.current;
      if (!currentChannel) return;
      const controller = new AbortController();
      inFlight.current = controller;
      try {
        const next = await observeBoardCoach(
          { date: boardDate, trigger },
          controller.signal,
        );
        if (!alive.current || controller.signal.aborted) return;
        setResult((previous) => merge(previous, next));
        if (next.ambient_line) currentChannel.setAmbientLine(next.ambient_line);
      } catch {
        // A coach read is an enhancement: a failed (or aborted) observe never
        // breaks the board and never surfaces an error.
      } finally {
        if (inFlight.current === controller) inFlight.current = null;
      }
    },
    [boardDate],
  );

  const fire = useCallback(
    (trigger: BoardCoachTrigger) => {
      if (!enabled || fired.current.has(trigger)) return;
      fired.current.add(trigger);
      void observe(trigger);
    },
    [enabled, observe],
  );

  const hasBoard = board !== null;
  useEffect(() => {
    if (!hasBoard || !enabled) return;
    // Let the board paint before asking the coach; the cleanup also means a
    // fast unmount never abandons a request it no longer cares about.
    const timer = window.setTimeout(() => void observe("opened"), 0);
    return () => window.clearTimeout(timer);
  }, [hasBoard, enabled, observe]);

  async function dismiss() {
    const signal = result?.observation;
    if (!signal) return;
    try {
      await dismissBoardCoach(signal.signal_id);
      setResult((previous) =>
        previous ? { ...previous, observation: null, more: false } : previous,
      );
    } catch {
      toast({
        message: "Couldn't dismiss that observation.",
        tone: "danger",
      });
    }
  }

  function dismissAmbient() {
    setResult((previous) =>
      previous ? { ...previous, ambient_line: null } : previous,
    );
    channel?.setAmbientLine(null);
  }

  async function replyInChat(line: string) {
    if (!channel) return;
    await channel.replyInChat(line);
    dismissAmbient();
  }

  async function acceptSuggestion(suggestion: BoardSuggestion) {
    if (!viewActions || !componentId || !actions?.capture) return;
    setAcceptingSuggestionId(suggestion.id);
    try {
      // Accepting is an ordinary tasks.create through the view allowlist; the
      // coach itself never writes anything.
      await viewActions.invokeAction(componentId, "capture", {
        title: suggestion.title,
      });
      setResult((previous) =>
        previous
          ? {
              ...previous,
              suggestions: previous.suggestions.filter(
                (item) => item.id !== suggestion.id,
              ),
            }
          : previous,
      );
      toast({ message: `Added "${suggestion.title}" to the board.` });
    } catch {
      toast({
        message: "Couldn't add that card. The board is unchanged.",
        tone: "danger",
      });
    } finally {
      setAcceptingSuggestionId(null);
    }
  }

  return {
    observation: result?.observation ?? null,
    ambientLine: result?.ambient_line ?? null,
    suggestions: result?.suggestions ?? [],
    learningCard: result?.learning_card ?? null,
    more: result?.more ?? false,
    acceptingSuggestionId,
    dismiss,
    dismissAmbient,
    replyInChat,
    acceptSuggestion,
    notifyCardAdded: () => fire("card_added"),
    notifyCrossedOff: () => fire("first_cross_off"),
    notifyPulledToToday: (card) => {
      if (isStale(card)) fire("stale_pulled");
    },
    notifyOvercommitted: (todayCards) => {
      const workCards = todayCards.filter(
        (card) => card.life_area === "work",
      ).length;
      if (workCards >= OVERCOMMITTED_WORK_CARDS) fire("overcommitted");
    },
  };
}
