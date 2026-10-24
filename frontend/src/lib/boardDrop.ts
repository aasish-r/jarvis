import type {
  BoardCard,
  BoardNeighbours,
  BoardPlaceZone,
  BoardZone,
  BoardZones,
} from "../types/whiteboard";

/**
 * Where a released board drag lands. The board is one canvas of sections: a
 * note can be grabbed anywhere on it and dropped on any other zone, so the
 * decision lives here — out of the pointer wiring — and is unit-testable.
 *
 * Droppable zone ids are namespaced so a drop can never be mistaken for a card.
 */
export const ZONE_DROP_PREFIX = "board-zone-";

const PLACE_ZONE_IDS: readonly BoardPlaceZone[] = [
  "today",
  "this_week",
  "someday",
];

const ZONE_IDS: readonly BoardZone[] = [...PLACE_ZONE_IDS, "crossed_off"];

function isZone(value: string): value is BoardZone {
  return (ZONE_IDS as readonly string[]).includes(value);
}

/** The drop a released drag describes, or null when it is a no-op. */
export type BoardDrop =
  | { kind: "place"; zone: BoardPlaceZone; neighbours?: BoardNeighbours }
  | { kind: "complete" };

export interface BoardDropInput {
  zones: BoardZones;
  /** The note being dragged; only a note on a place zone can move. */
  card: BoardCard;
  /** The dnd-kit `over` id: a card's task id or a namespaced zone id. */
  overId: string | null;
}

/**
 * The collisions dnd-kit should resolve a release against. Callers pair this
 * with `pointerWithin`, so a release outside every droppable — notably over the
 * folded second row's bar — is a no-op instead of snapping to the nearest
 * section. Among the droppables under the pointer a card wins over its zone:
 * dropping onto a note names the position the user aimed at, while the zone
 * alone can only append.
 */
export function pickBoardCollision<T extends { id: string | number }>(
  collisions: T[],
): T[] {
  const overCard = collisions.find(
    (collision) => !String(collision.id).startsWith(ZONE_DROP_PREFIX),
  );
  return overCard ? [overCard] : collisions;
}

function findCard(zones: BoardZones, taskId: string): BoardCard | undefined {
  for (const cards of Object.values(zones)) {
    const found = cards.find((card) => card.task_id === taskId);
    if (found) return found;
  }
  return undefined;
}

/**
 * The neighbours for a placement. SOMEDAY's order belongs to the backlog
 * drawer, so a card parked there names no position; the two day zones do.
 */
function neighboursFor(
  target: BoardPlaceZone,
  remaining: BoardCard[],
  overTaskId: string | null,
): BoardNeighbours | undefined {
  if (target === "someday") return undefined;
  const found = overTaskId
    ? remaining.findIndex((card) => card.task_id === overTaskId)
    : remaining.length;
  const index = found === -1 ? remaining.length : found;
  return {
    beforeTaskId: remaining[index]?.task_id,
    afterTaskId: remaining[index - 1]?.task_id,
  };
}

/**
 * Resolve one released drag. Everything outside the place zones is a no-op:
 * CROSSED OFF is entered by dropping on it (a completion) but never dragged
 * out of, because restoring is the completion button/menu's job.
 */
export function resolveBoardDrop({
  zones,
  card,
  overId,
}: BoardDropInput): BoardDrop | null {
  if (!overId) return null;
  if (card.zone === "crossed_off") return null;

  let target: BoardZone;
  let overTaskId: string | null = null;

  if (overId.startsWith(ZONE_DROP_PREFIX)) {
    const zone = overId.slice(ZONE_DROP_PREFIX.length);
    if (!isZone(zone)) return null;
    target = zone;
  } else {
    const overCard = findCard(zones, overId);
    if (
      !overCard ||
      overCard.task_id === card.task_id ||
      overCard.zone === "crossed_off"
    ) {
      return null;
    }
    target = overCard.zone;
    overTaskId = overCard.task_id;
  }

  // A drop inside the note's own section only means something in TODAY, the one
  // manually ordered zone; elsewhere the read owns the order.
  if (target === card.zone && target !== "today") return null;

  if (target === "crossed_off") return { kind: "complete" };

  const remaining = zones[target].filter(
    (item) => item.task_id !== card.task_id,
  );
  return {
    kind: "place",
    zone: target,
    neighbours: neighboursFor(target, remaining, overTaskId),
  };
}
