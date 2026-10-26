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
import { suggestionAccept } from "../lib/boardSuggestion";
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
  /** The View Component id + allowlist an accepted suggestion writes through. */
  componentId?: string;
  actions?: Record<string, ViewComponentAction>;
}

/**
 * The coach margin's state machine. `observe` runs once on board open and once
 * per qualifying gesture in a session — a `fired` set guards duplicates. A task
 * write is the exception: `refresh` re-reads on demand, as often as the user
 * writes. Nothing here runs on a timer. Every fact and line comes from the
 * server; the client never invents coach copy.
 */
export interface BoardCoachState {
  observation: BoardObservation | null;
  /** The coach's one line; the margin is now its only surface (round 2). */
  ambientLine: string | null;
  suggestions: BoardSuggestion[];
  learningCard: BoardLearningCard | null;
  more: boolean;
  /** The suggestion whose board gesture is in flight, if any. */
  acceptingSuggestionId: string | null;
  dismiss(): Promise<void>;
  /**
   * Accept: one board gesture on the existing card the suggestion names
   * (`Keep it today`, `Add to today`, `Add to this week`). Decision
   * suggestions have no accept.
   */
  acceptSuggestion(suggestion: BoardSuggestion): Promise<void>;
  /** Discuss: a normal user-initiated chat turn about the suggestion. */
  discussSuggestion(suggestion: BoardSuggestion): Promise<void>;
  /**
   * Re-read the coach after a write it reflects landed (`board_changed`). The
   * read that follows a write is the truth, so this replaces the previous
   * surfaces instead of merging them: a write can leave the coach with nothing
   * to say. Unlike the gesture triggers it is not once-per-session.
   */
  refresh(changedTaskId?: string): Promise<void>;
  /** Capture wired later: the board has no add-note surface yet. */
  notifyCardAdded(): void;
  notifyCrossedOff(): void;
  notifyPulledToToday(card: BoardCard, todayCards?: BoardCard[]): void;
  notifyOvercommitted(todayCards: BoardCard[]): void;
}

/**
 * Keep the last non-empty answer for each surface; a later null never erases.
 * A suggestion the user already accepted is dropped from both sides: the
 * server re-derives suggestions from the board on every observe, so a read
 * that lands after the write (or before the board refreshes) would otherwise
 * put the accepted suggestion straight back.
 */
function merge(
  previous: BoardObserveResponse | null,
  next: BoardObserveResponse,
  handled: ReadonlySet<string>,
): BoardObserveResponse {
  const keep = (suggestions: BoardSuggestion[]) =>
    suggestions.filter((suggestion) => !handled.has(suggestion.id));
  return {
    observation: next.observation ?? previous?.observation ?? null,
    ambient_line: next.ambient_line ?? previous?.ambient_line ?? null,
    suggestions: next.suggestions.length
      ? keep(next.suggestions)
      : keep(previous?.suggestions ?? []),
    learning_card: next.learning_card ?? previous?.learning_card ?? null,
    more: next.more || Boolean(previous?.more),
  };
}

/**
 * The post-write read: unlike `merge`, an empty surface is an answer. The user
 * just changed something the margin reflects, so the next read is the truth
 * about it — a suggestion set or learning card that came back empty must leave
 * the margin, never fall back to the state the write invalidated. The
 * observation stays sticky, except when it was about the card that just
 * changed: that write may have removed what it described.
 */
function applyRefresh(
  previous: BoardObserveResponse | null,
  next: BoardObserveResponse,
  handled: ReadonlySet<string>,
  changedTaskId: string | undefined,
): BoardObserveResponse {
  const previousObservation = previous?.observation ?? null;
  const observationIsStale =
    changedTaskId !== undefined &&
    previousObservation?.subject_task_id === changedTaskId;
  return {
    observation:
      next.observation ?? (observationIsStale ? null : previousObservation),
    ambient_line: next.ambient_line,
    suggestions: next.suggestions.filter(
      (suggestion) => !handled.has(suggestion.id),
    ),
    learning_card: next.learning_card,
    more: next.more,
  };
}

function isStale(card: BoardCard): boolean {
  return (
    card.carried_days >= STALE_CARRIED_DAYS ||
    card.deferred_count >= STALE_DEFERRED_COUNT
  );
}

/**
 * The Discuss turn in the user's voice. `title` is the coach's instruction
 * line, so it is only ever a fallback name; `task_title` is the real task.
 */
function discussMessage(suggestion: BoardSuggestion): string {
  const task = suggestion.task_title;
  switch (suggestion.kind) {
    case "carried":
      return `Can we talk about "${task}"? It's been ${suggestion.reason} — should it stay on today's board, or go back to the backlog?`;
    case "due_today":
      return `Can we talk about "${task}"? It's ${suggestion.reason} — should I put it on today's board?`;
    case "due_this_week":
      return `Can we talk about "${task}"? It's ${suggestion.reason} — should I give it a day this week?`;
    case "quick_win":
      return `Can we talk about "${task}"? It looks like a quick win. Should I put it on today's board?`;
    case "stale":
      return `Can we talk about "${task}"? It's been ${suggestion.reason} — is it still worth keeping?`;
    default:
      return `Can we talk about "${task}"? ${suggestion.reason}`;
  }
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
  // Suggestions the user accepted this session; surviving observes never
  // re-offer them. Undoing the gesture removes the id so the fact can return.
  const handled = useRef<Set<string>>(new Set());
  const alive = useRef(true);
  const inFlight = useRef<AbortController | null>(null);
  // The margin rides the shell's client-only seam; without it (a static Pane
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
      if (!channel) return;
      const controller = new AbortController();
      inFlight.current = controller;
      try {
        const next = await observeBoardCoach(
          { date: boardDate, trigger },
          controller.signal,
        );
        if (!alive.current || controller.signal.aborted) return;
        setResult((previous) => merge(previous, next, handled.current));
      } catch {
        // A coach read is an enhancement: a failed (or aborted) observe never
        // breaks the board and never surfaces an error.
      } finally {
        if (inFlight.current === controller) inFlight.current = null;
      }
    },
    [boardDate, channel],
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

  /**
   * A write the margin reflects landed (a task edit/status move from the card
   * detail, or a learning edit/archive): re-read the coach for the same board
   * day. The channel guard matches the gesture triggers (no shell, no coach
   * surface), and a refresh supersedes any read still in flight — the newest
   * write wins. The `fired` set is deliberately bypassed: a user may write many
   * times a session.
   */
  async function refresh(changedTaskId?: string) {
    if (!enabled) return;
    inFlight.current?.abort();
    const controller = new AbortController();
    inFlight.current = controller;
    try {
      const next = await observeBoardCoach(
        { date: boardDate, trigger: "board_changed" },
        controller.signal,
      );
      if (!alive.current || controller.signal.aborted) return;
      setResult((previous) =>
        applyRefresh(previous, next, handled.current, changedTaskId),
      );
    } catch {
      // Same rule as an observe: a coach read is an enhancement, so a failed (or
      // superseded) refresh never breaks the board and never surfaces an error.
    } finally {
      if (inFlight.current === controller) inFlight.current = null;
    }
  }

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

  async function acceptSuggestion(suggestion: BoardSuggestion) {
    const accept = suggestionAccept(suggestion);
    if (!accept) return;
    if (!viewActions || !componentId || !actions?.board_update) return;
    const taskId = suggestion.task_id;
    const cardTitle = suggestion.task_title;
    setAcceptingSuggestionId(suggestion.id);
    try {
      // One board gesture on the card the suggestion names: the coach never
      // creates a task, and the instruction line never becomes a card title.
      // `due_this_week` also carries the card's own due date.
      const result = await viewActions.invokeAction(
        componentId,
        "board_update",
        { task_id: taskId, gesture: "place", ...accept.params },
      );
      if (result.status === "pending") {
        // A staged write has not landed; keep the suggestion available.
        toast({ message: "Confirm in the panel." });
        return;
      }
      handled.current.add(suggestion.id);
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
      const actionId = result.action_id;
      if (!actionId) {
        toast({ message: accept.done(cardTitle) });
        return;
      }
      const undo = async () => {
        try {
          await viewActions.undoAction(actionId);
          // The card is back where it was, so the suggestion is true again;
          // drop the guard and let the next observe re-offer it.
          handled.current.delete(suggestion.id);
        } catch {
          toast({ message: "Couldn't undo that.", tone: "danger" });
        }
      };
      toast({
        message: accept.done(cardTitle),
        actionLabel: "Undo",
        onAction: () => void undo(),
      });
    } catch {
      toast({
        message: "Couldn't move that card. The board is unchanged.",
        tone: "danger",
      });
    } finally {
      setAcceptingSuggestionId(null);
    }
  }

  async function discussSuggestion(suggestion: BoardSuggestion) {
    if (!channel) return;
    // A normal user-initiated turn about the suggestion. Nothing is created
    // and the suggestion stays available. The message names the real task —
    // never the coach's instruction sentence — and asks the relevant question.
    await channel.send(discussMessage(suggestion));
  }

  return {
    observation: result?.observation ?? null,
    ambientLine: result?.ambient_line ?? null,
    suggestions: result?.suggestions ?? [],
    learningCard: result?.learning_card ?? null,
    more: result?.more ?? false,
    acceptingSuggestionId,
    dismiss,
    acceptSuggestion,
    discussSuggestion,
    refresh,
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
