import { pointerWithin, type CollisionDetection } from "@dnd-kit/core";
import { type BoardZone, type BoardZones } from "../../types/whiteboard";
import { pickBoardCollision } from "../../lib/boardDrop";

export type ZoneDef = { id: BoardZone; label: string };

/** The folded second row: its open state and how much THIS WEEK + SOMEDAY hold. */
export type LaterRow = { open: boolean; count: number };

/**
 * The board reads as two rows. The first row is the day itself: what is left
 * to do beside what already got crossed off. The second row is everything
 * beyond the day — this week and the backlog — and it stays folded away until
 * asked for, so the screen answers "what do I do now?" before "what is left?".
 */
export const ROW_ONE_ZONES: ZoneDef[] = [
  { id: "today", label: "Today" },
  { id: "crossed_off", label: "Crossed off" },
];

export const ROW_TWO_ZONES: ZoneDef[] = [
  { id: "this_week", label: "This week" },
  { id: "someday", label: "Someday" },
];

export const ZONES: ZoneDef[] = [...ROW_ONE_ZONES, ...ROW_TWO_ZONES];

/** The second row's control and its target share this id. */
export const LATER_ROW_ID = "whiteboard-later-row";

export const EMPTY_ZONES: BoardZones = {
  today: [],
  this_week: [],
  someday: [],
  crossed_off: [],
};

export const CROSSED_ONLY_NOTE =
  "Everything else is clear. Here's what you crossed off.";

/** Why the scheduling action can't run: the handoff has nothing to send. */
export const NOTHING_TODAY_NOTE = "Nothing on today's board";

/**
 * Press-and-hold before a card drags. Holding anywhere on a note grabs it, so
 * an ordinary click on its buttons or menu stays an ordinary click (#round 5).
 */
export const DRAG_DELAY_MS = 200;

/** How far the pointer may drift before the held press stops counting as one. */
export const DRAG_TOLERANCE_PX = 8;

/**
 * How much of the first screen the day row may use. The subtraction is the
 * off-canvas chrome above it — nav, board header, the fold row and their gaps —
 * kept a little short so an expanded later row starts inside the first screen.
 * This is the board's one deliberate scroll region: without it a dense Today
 * pushes THIS WEEK & SOMEDAY thousands of pixels down the page.
 */
export const DAY_ROW_FIRST_SCREEN = "max-h-[calc(100vh-17rem)]";

/** Expanded, the day row gives the screen to the later row. */
export const DAY_ROW_WITH_LATER_ROW = "max-h-96";

/**
 * Only what the pointer is actually over can receive a release. Over the folded
 * second row (or the coach margin) the collision list is empty, so the drop is
 * a no-op instead of snapping to whichever section happens to be nearest.
 */
export const boardCollisionDetection: CollisionDetection = (args) =>
  pickBoardCollision(pointerWithin(args));

export const ZONE_STYLE: Record<
  BoardZone,
  { panel: string; tape: string; hint: string }
> = {
  today: {
    panel: "border-accent-gold-soft/50 bg-note-butter/20",
    tape: "bg-accent-gold-pale text-text-secondary",
    hint: "top-left comes first",
  },
  this_week: {
    panel: "border-border-default bg-note-sand/25",
    tape: "bg-accent-gold-pale/80 text-text-secondary",
    hint: "next seven days",
  },
  someday: {
    panel: "border-border-subtle bg-note-cream/60",
    tape: "bg-accent-gold-pale/70 text-text-secondary",
    hint: "not never",
  },
  crossed_off: {
    panel: "border-dashed border-border-default bg-bg-page/60",
    tape: "bg-bg-chip text-text-muted",
    hint: "click one to put it back",
  },
};
