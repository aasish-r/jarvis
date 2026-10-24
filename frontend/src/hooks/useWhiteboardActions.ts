import { useState } from "react";
import { deleteTask } from "../api/tasks";
import type {
  BoardCard,
  BoardNeighbours,
  BoardPlaceZone,
  BoardZones,
  NoteColor,
  WhiteboardRead,
} from "../types/whiteboard";
import { useToast, useConfirm } from "../ui";
import { useViewActions } from "../viewComponents/ViewActionsContext";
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
  remove(card: BoardCard): void;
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
  const viewActions = useViewActions();
  const toast = useToast();
  const confirm = useConfirm();
  const [local, setLocal] = useState<{
    board: WhiteboardRead | null;
    zones: BoardZones;
  } | null>(null);
  const [busyTaskId, setBusyTaskId] = useState<string | null>(null);

  const zones =
    local && local.board === board
      ? local.zones
      : (board?.zones ?? EMPTY_ZONES);

  async function undo(actionId: string) {
    if (!viewActions) return;
    try {
      await viewActions.undoAction(actionId);
      setLocal(null);
    } catch {
      toast({
        message: "Couldn't undo that one. The board will refresh.",
        tone: "danger",
      });
    }
  }

  async function run(
    actionId: string,
    taskId: string,
    params: Record<string, unknown>,
    optimistic: BoardZones,
    message: string,
  ) {
    if (!viewActions || !componentId || !actions?.[actionId]) return;
    setLocal({ board, zones: optimistic });
    setBusyTaskId(taskId);
    try {
      const result = await viewActions.invokeAction(
        componentId,
        actionId,
        params,
      );
      if (result.status === "pending") {
        // A staged action has not landed; put the card back while the panel
        // asks for confirmation.
        setLocal(null);
        toast({ message: "Confirm in the panel." });
        return;
      }
      if (result.action_id) {
        const undoId = result.action_id;
        toast({
          message,
          actionLabel: "Undo",
          onAction: () => void undo(undoId),
        });
      } else {
        toast({ message });
      }
    } catch {
      // A failed write never leaves the card in a place the server refused.
      setLocal(null);
      toast({
        message: "That didn't stick. The card is back where it was.",
        tone: "danger",
      });
    } finally {
      setBusyTaskId(null);
    }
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
     * Delete is the card menu's one destructive edit. It rides the repo's one
     * confirmation primitive (`useConfirm`), then calls the ordinary task
     * DELETE — not a board gesture and not a trust-spine Capability, because a
     * destructive Capability would stage its confirmation in the Conversation
     * and replace the board. The write declares the `tasks` Effect, so the
     * board refetches without a manual refetch here.
     */
    remove(card) {
      void (async () => {
        const confirmed = await confirm({
          title: "Delete task",
          message: `Delete “${card.title}”? This can't be undone.`,
          confirmLabel: "Delete",
          tone: "danger",
        });
        if (!confirmed) return;
        const optimistic = withoutCard(zones, card.task_id);
        setLocal({ board, zones: optimistic });
        setBusyTaskId(card.task_id);
        try {
          await deleteTask(card.task_id);
          toast({ message: "Deleted." });
        } catch {
          setLocal(null);
          toast({
            message: "Couldn't delete that card. It's back on the board.",
            tone: "danger",
          });
        } finally {
          setBusyTaskId(null);
        }
      })();
    },
  };
}
