import { type BoardCoachState } from "../../hooks/useBoardCoach";
import { type WhiteboardActionHandlers } from "../../hooks/useWhiteboardActions";
import {
  type BoardCard,
  type BoardNeighbours,
  type BoardPlaceZone,
} from "../../types/whiteboard";
import { type WhiteboardCardHandlers } from "../WhiteboardCard";

/** Move one place up within a manual zone; neighbours describe the new slot. */
export function earlierNeighbours(
  cards: BoardCard[],
  taskId: string,
): BoardNeighbours {
  const index = cards.findIndex((card) => card.task_id === taskId);
  const remaining = cards.filter((card) => card.task_id !== taskId);
  const target = index - 1;
  return {
    beforeTaskId: remaining[target]?.task_id,
    afterTaskId: remaining[target - 1]?.task_id,
  };
}

/** Move one place down within a manual zone; neighbours describe the new slot. */
export function laterNeighbours(
  cards: BoardCard[],
  taskId: string,
): BoardNeighbours {
  const index = cards.findIndex((card) => card.task_id === taskId);
  const remaining = cards.filter((card) => card.task_id !== taskId);
  const target = index + 1;
  return {
    beforeTaskId: remaining[target]?.task_id,
    afterTaskId: remaining[target - 1]?.task_id,
  };
}

/**
 * The controls for one card. Every gesture has a button/menu equivalent here;
 * the drag surface only supplies the extra pointer affordance. Opening the
 * detail editor and asking to delete are host concerns, so they arrive as
 * callbacks and stay undefined on a read-only preview.
 */
export function handlersFor(
  card: BoardCard,
  zoneCards: BoardCard[],
  boardActions: WhiteboardActionHandlers,
  onOpenCard?: (card: BoardCard) => void,
  onRequestDelete?: (card: BoardCard) => void,
): WhiteboardCardHandlers {
  const index = zoneCards.findIndex((item) => item.task_id === card.task_id);
  const isToday = card.zone === "today";
  const crossedOff = card.zone === "crossed_off";
  return {
    busy: boardActions.busyTaskId === card.task_id,
    canMoveEarlier: isToday && index > 0,
    canMoveLater: isToday && index >= 0 && index < zoneCards.length - 1,
    onOpen: onOpenCard ? () => onOpenCard(card) : undefined,
    onComplete: crossedOff ? undefined : () => boardActions.complete(card),
    onRestore: crossedOff ? () => boardActions.restore(card) : undefined,
    onMoveEarlier: isToday
      ? () =>
          boardActions.place(
            card,
            "today",
            earlierNeighbours(zoneCards, card.task_id),
          )
      : undefined,
    onMoveLater: isToday
      ? () =>
          boardActions.place(
            card,
            "today",
            laterNeighbours(zoneCards, card.task_id),
          )
      : undefined,
    onMoveTo: crossedOff
      ? undefined
      : (zone: BoardPlaceZone) => boardActions.place(card, zone),
    onColor: crossedOff
      ? undefined
      : (color) => boardActions.color(card, color),
    onDelete: onRequestDelete ? () => onRequestDelete(card) : undefined,
  };
}

/**
 * Fire the coach's once-per-session gesture triggers alongside a board write.
 * The hook itself guards duplicates; this only names the two gestures the
 * board can qualify today (a stale card pulled to TODAY, and the overcommitted
 * shape). "Card added" is reserved for the capture surface that lands later.
 */
export function withCoachTriggers(
  boardActions: WhiteboardActionHandlers,
  coach: BoardCoachState,
): WhiteboardActionHandlers {
  return {
    ...boardActions,
    place(card, zone, neighbours) {
      boardActions.place(card, zone, neighbours);
      if (zone !== "today") return;
      const todayAfter = [
        ...boardActions.zones.today.filter(
          (item) => item.task_id !== card.task_id,
        ),
        { ...card, zone },
      ];
      coach.notifyPulledToToday(card, todayAfter);
      coach.notifyOvercommitted(todayAfter);
    },
    complete(card) {
      boardActions.complete(card);
      coach.notifyCrossedOff();
    },
  };
}
