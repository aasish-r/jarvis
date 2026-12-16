import { useState } from "react";
import { deleteTask, restoreTask, skipTask } from "../api/tasks";
import { todayLocalIso } from "../lib/dates";
import type {
  BoardCard,
  BoardNeighbours,
  BoardPlaceZone,
  BoardZones,
  NoteColor,
  WhiteboardRead,
} from "../types/whiteboard";
import { useToast } from "../ui";
import { useViewActionInvoker } from "./useViewActionInvoker";
import type { ViewComponentAction } from "../viewComponents/registry";

const EMPTY_ZONES: BoardZones = {
  today: [],
  this_week: [],
  someday: [],
  crossed_off: [],
};

const PLACE_LABELS: Record<BoardPlaceZone, string> = {
  today: "Today",
  this_week: "This week",
  someday: "Someday",
};

/**
 * Everything the board surface needs to act: the zones to render (with the
 * latest optimistic gesture applied), the four board gestures and the card's
 * destructive delete. Ticket 1's read is the source of truth; an action is shown
 * immediately and reverts on failure.
 */
export interface WhiteboardActionHandlers {
  zones: BoardZones;
  busyTaskId: string | null;
  place(
    card: BoardCard,
    zone: BoardPlaceZone,
    neighbours?: BoardNeighbours,
  ): void;
  complete(card: BoardCard): void;
  restore(card: BoardCard): void;
  color(card: BoardCard, color: NoteColor | null): void;
  /** Delete at once; the toast's Undo restores it (no confirmation). */
  remove(card: BoardCard): void;
  /** Skip a card; it stays on Today, dimmed, until tomorrow. Undo restores it. */
  skip(card: BoardCard): void;
  /** Bring a skipped card back to the open list. */
  unskip(card: BoardCard): void;
  /** Pull any open task (backlog included) into today. */
  pull(taskId: string): void;
  /** Create a task for today through the ordinary create path. */
  create(title: string): void;
}

function withoutCard(zones: BoardZones, taskId: string): BoardZones {
  return {
    today: zones.today.filter((card) => card.task_id !== taskId),
    this_week: zones.this_week.filter((card) => card.task_id !== taskId),
    someday: zones.someday.filter((card) => card.task_id !== taskId),
    crossed_off: zones.crossed_off.filter((card) => card.task_id !== taskId),
  };
}

/** The index a drop lands at, from the neighbours the gesture names. */
function insertionIndex(
  cards: BoardCard[],
  neighbours: BoardNeighbours | undefined,
): number {
  if (neighbours?.beforeTaskId) {
    const index = cards.findIndex(
      (card) => card.task_id === neighbours.beforeTaskId,
    );
    if (index !== -1) return index;
  }
  if (neighbours?.afterTaskId) {
    const index = cards.findIndex(
      (card) => card.task_id === neighbours.afterTaskId,
    );
    if (index !== -1) return index + 1;
  }
  return cards.length;
}

function withCard(
  zones: BoardZones,
  zone: BoardPlaceZone,
  index: number,
  card: BoardCard,
): BoardZones {
  const next = [...zones[zone]];
  next.splice(Math.max(0, Math.min(index, next.length)), 0, card);
  return { ...zones, [zone]: next };
}

/**
 * The board's single write path: every gesture goes through the allowlisted
 * `board_update` / `complete` View Component actions on the Conversation trust
 * spine. Ambient writes come back with an action id and no assistant message,
 * so the toast owns Undo.
 *
 * Optimistic state is derived from the read reference it was built for: when a
 * new read arrives (the `tasks` effect refetches it), the server order wins.
 */
export function useWhiteboardActions(
  board: WhiteboardRead | null,
  componentId: string | undefined,
  actions: Record<string, ViewComponentAction> | undefined,
): WhiteboardActionHandlers {
  const toast = useToast();
  const invoker = useViewActionInvoker(componentId, actions);
  const [local, setLocal] = useState<{
    board: WhiteboardRead | null;
    zones: BoardZones;
  } | null>(null);
  // The direct-DELETE write (`remove`) is not a trust-spine action, so it keys
  // its own busy state; spine gestures read the invoker's single-flight key.
  const [removingTaskId, setRemovingTaskId] = useState<string | null>(null);

  const zones =
    local && local.board === board
      ? local.zones
      : (board?.zones ?? EMPTY_ZONES);

  const busyTaskId = invoker.busyItemId ?? removingTaskId;

  /**
   * One board gesture through the invoker's write lifecycle: the optimistic
   * zones go on before the spine call, come off when the write is staged for
   * confirmation or rejects, and the toast owns Undo for an ambient write.
   */
  async function run(
    actionId: string,
    taskId: string,
    params: Record<string, unknown>,
    optimistic: BoardZones,
    message: string,
  ) {
    await invoker.run({
      actionId,
      itemId: taskId,
      params,
      optimistic: {
        apply: () => setLocal({ board, zones: optimistic }),
        rollback: () => setLocal(null),
      },
      pendingMessage: "Confirm in the conversation.",
      successMessage: message,
      failureMessage: "That didn't stick. The card is back where it was.",
      undo: {
        onUndone: () => setLocal(null),
        failureMessage: "Couldn't undo that one. The board will refresh.",
      },
    });
  }

  return {
    zones,
    busyTaskId,

    place(card, zone, neighbours = {}) {
      if (card.zone === "crossed_off") return;
      const remaining = withoutCard(zones, card.task_id);
      const index = insertionIndex(remaining[zone], neighbours);
      const optimistic = withCard(remaining, zone, index, { ...card, zone });
      const params: Record<string, unknown> = {
        task_id: card.task_id,
        gesture: "place",
        zone,
      };
      // Neighbours are meaningless for a backlog placement; the drawer owns
      // SOMEDAY order (#223). For the two day zones they are the new position.
      if (zone !== "someday") {
        if (neighbours.afterTaskId) {
          params.after_task_id = neighbours.afterTaskId;
        }
        if (neighbours.beforeTaskId) {
          params.before_task_id = neighbours.beforeTaskId;
        }
      }
      void run(
        "board_update",
        card.task_id,
        params,
        optimistic,
        `Moved to ${PLACE_LABELS[zone]}.`,
      );
    },

    complete(card) {
      if (card.zone === "crossed_off") return;
      const remaining = withoutCard(zones, card.task_id);
      const optimistic: BoardZones = {
        ...remaining,
        crossed_off: [
          {
            ...card,
            zone: "crossed_off",
            completed_at: new Date().toISOString(),
          },
          ...remaining.crossed_off,
        ],
      };
      void run(
        "complete",
        card.task_id,
        { task_id: card.task_id },
        optimistic,
        "Crossed off.",
      );
    },

    restore(card) {
      if (card.zone !== "crossed_off") return;
      const remaining = withoutCard(zones, card.task_id);
      // Restore un-completes in place: a card that still has a day returns to
      // TODAY (carried) or THIS WEEK, otherwise to the backlog.
      const zone: BoardPlaceZone = card.scheduled_date
        ? card.scheduled_date <= (board?.date ?? "")
          ? "today"
          : "this_week"
        : "someday";
      const optimistic = withCard(remaining, zone, remaining[zone].length, {
        ...card,
        zone,
        completed_at: null,
      });
      void run(
        "board_update",
        card.task_id,
        { task_id: card.task_id, gesture: "restore" },
        optimistic,
        "Back on the board.",
      );
    },

    color(card, color) {
      const paint = (cards: BoardCard[]) =>
        cards.map((item) =>
          item.task_id === card.task_id ? { ...item, note_color: color } : item,
        );
      const optimistic: BoardZones = {
        today: paint(zones.today),
        this_week: paint(zones.this_week),
        someday: paint(zones.someday),
        crossed_off: paint(zones.crossed_off),
      };
      void run(
        "board_update",
        card.task_id,
        { task_id: card.task_id, gesture: "color", color },
        optimistic,
        color ? `Tinted ${color}.` : "Automatic tint restored.",
      );
    },

    /**
     * Delete is soft: the row leaves at once and the toast's Undo restores it
     * (`POST /tasks/{id}/restore`), so no confirmation stands in the way (G7).
     * It is the ordinary task DELETE, not a trust-spine Capability, because a
     * destructive Capability would stage its confirmation in the Conversation
     * and replace the surface. The write declares the `tasks` Effect, so the
     * board refetches without a manual refetch here.
     */
    remove(card) {
      void (async () => {
        setLocal({ board, zones: withoutCard(zones, card.task_id) });
        setRemovingTaskId(card.task_id);
        try {
          await deleteTask(card.task_id);
          toast({
            message: "Deleted.",
            actionLabel: "Undo",
            onAction: () => {
              void restoreTask(card.task_id)
                .then(() => setLocal(null))
                .catch(() =>
                  toast({ message: "Couldn't undo that.", tone: "danger" }),
                );
            },
          });
        } catch {
          setLocal(null);
          toast({
            message: "Couldn't delete that task. It's back on the list.",
            tone: "danger",
          });
        } finally {
          setRemovingTaskId(null);
        }
      })();
    },

    skip(card) {
      void (async () => {
        setLocal({
          board,
          zones: {
            ...zones,
            today: zones.today.map((item) =>
              item.task_id === card.task_id
                ? { ...item, status: "skipped" }
                : item,
            ),
          },
        });
        setRemovingTaskId(card.task_id);
        try {
          await skipTask(card.task_id);
          toast({
            message: "Skipped.",
            actionLabel: "Undo",
            onAction: () => {
              void restoreTask(card.task_id)
                .then(() => setLocal(null))
                .catch(() =>
                  toast({ message: "Couldn't undo that.", tone: "danger" }),
                );
            },
          });
        } catch {
          setLocal(null);
          toast({
            message: "Couldn't skip that task. It's back on the list.",
            tone: "danger",
          });
        } finally {
          setRemovingTaskId(null);
        }
      })();
    },

    unskip(card) {
      void (async () => {
        setLocal({
          board,
          zones: {
            ...zones,
            today: zones.today.map((item) =>
              item.task_id === card.task_id
                ? { ...item, status: "scheduled" }
                : item,
            ),
          },
        });
        setRemovingTaskId(card.task_id);
        try {
          await restoreTask(card.task_id);
        } catch {
          setLocal(null);
          toast({ message: "Couldn't restore that task.", tone: "danger" });
        } finally {
          setRemovingTaskId(null);
        }
      })();
    },

    pull(taskId) {
      void run(
        "board_update",
        taskId,
        { task_id: taskId, gesture: "place", zone: "today" },
        zones,
        "Added to today.",
      );
    },

    create(title) {
      void (async () => {
        const result = await invoker.run({
          actionId: "capture",
          itemId: "new-task",
          // Before the board loads there is no board date; today is what the
          // owner sees on screen 1, so the new task still lands on Today.
          params: { title, scheduled_date: board?.date ?? todayLocalIso() },
          failureMessage: "Couldn't add that task. Try again.",
          successMessage: (outcome) =>
            outcome.output?.needs_clarification
              ? String(
                  outcome.output.message ??
                    "That looks like a task you already have.",
                )
              : "Added to today.",
          undo: {
            onUndone: () => setLocal(null),
            failureMessage: "Couldn't undo that one.",
          },
        });
        if (result) setLocal(null);
      })();
    },
  };
}
