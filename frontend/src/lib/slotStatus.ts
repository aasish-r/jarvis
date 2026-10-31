import type { SlotStatus, TimeBlockOut } from "../types/planner";

/**
 * The one rules table for planner slot status.
 *
 * A slot's status is the only thing that decides which actions a renderer may
 * offer. The Workspace (GridBlock, TimeGrid), the day-calendar Pane
 * (PaneDayGrid), the slot editor, the Planner page and the drag hook all ask
 * this module instead of re-deriving `status === "..."`, so the two grids
 * cannot drift again.
 *
 * Decisions recorded here:
 *
 * - **The Pane's stricter rule wins.** Only a `planned` slot may be moved or
 *   resized (`canDrag`). A move is a silent plan edit — it rewrites the time
 *   span and records nothing — so a done or cancelled slot is out.
 * - **A done slot can be reopened.** `canReopen` is the Pane's existing
 *   `done -> planned` toggle, not the Workspace's disabled "Done" button.
 * - **The tick is the completion gesture.** It completes a `planned` block and
 *   nothing else; a done block is already resolved. There is no stored
 *   `missed` status any more.
 * - **An ended planned block is unanswered, derived at read time.**
 *   `isUnanswered(block, now)` is the display rule: status `planned`, has an
 *   `ends_at`, and that end is strictly before `now`. Both grids render it with
 *   the dashed/dim styling and the same tick still completes it; nothing is
 *   ever stored.
 * - **Cancel is the block's own gesture too.** The block's X (and the Pane and
 *   slot-editor popovers) writes one planner cancel with an optional reason;
 *   this table only decides whether the block may be opened.
 * - **Editing is not status-gated.** Every block may open its editor; a running
 *   session's is content-only because Finish owns its clock, but its task links
 *   are content the user can change while the timer runs (#335). The remaining
 *   status-driven rights are drag (planned only), tick (planned only), reopen
 *   (done only) and cancel (planned focus blocks only).
 *
 * The transitions are the legal manual edges the backend supports; they are
 * deliberately a table rather than a chain, because `done` reaches back to
 * `planned`.
 */
export const SLOT_STATUS_TRANSITIONS: Record<
  SlotStatus,
  readonly SlotStatus[]
> = {
  planned: ["in_progress", "done", "cancelled"],
  in_progress: ["done"],
  done: ["planned"],
  cancelled: [],
};

/** Every slot status, in lifecycle order. */
export const SLOT_STATUSES = Object.keys(
  SLOT_STATUS_TRANSITIONS,
) as SlotStatus[];

/** Display label for each status. */
export const SLOT_STATUS_LABELS: Record<SlotStatus, string> = {
  planned: "Planned",
  in_progress: "In progress",
  done: "Done",
  cancelled: "Cancelled",
};

/** A human label for any status string, humanizing unknown values. */
export function slotStatusLabel(status: string): string {
  return SLOT_STATUS_LABELS[status as SlotStatus] ?? status.replace(/_/g, " ");
}

/** Whether a manual move from `from` to `to` is allowed. */
export function canTransition(from: SlotStatus, to: SlotStatus): boolean {
  if (from === to) return false;
  return SLOT_STATUS_TRANSITIONS[from].includes(to);
}

/** Whether the block is the live focus timer. */
export function isRunning(block: Pick<TimeBlockOut, "status">): boolean {
  return block.status === "in_progress";
}

/** Whether the block was cancelled and is therefore terminal. */
export function isCancelled(block: Pick<TimeBlockOut, "status">): boolean {
  return block.status === "cancelled";
}

/**
 * Whether the day has an outcome for the block: it was marked done. A
 * cancellation is a terminal state but not an outcome.
 */
export function hasOutcome(block: Pick<TimeBlockOut, "status">): boolean {
  return block.status === "done";
}

/**
 * Whether the day is done asking about the block. A done block has an outcome;
 * a cancelled block is terminal too. `in_progress` is not resolved (Finish owns
 * it), and `planned` still waits on the user.
 */
export function isResolved(block: Pick<TimeBlockOut, "status">): boolean {
  return hasOutcome(block) || isCancelled(block);
}

/** Whether the block's tick may complete it: only a planned slot. */
export function canComplete(block: Pick<TimeBlockOut, "status">): boolean {
  return block.status === "planned";
}

/** Whether a done block can be reopened to planned. */
export function canReopen(block: Pick<TimeBlockOut, "status">): boolean {
  return block.status === "done";
}

/**
 * Whether the block may be moved or resized. Both rewrite the slot's time span,
 * and a move is a silent plan edit, so only a `planned` block is fair game: a
 * running timer (Finish owns it), a done block and a cancelled block are not
 * the plan any more.
 */
export function canDrag(block: Pick<TimeBlockOut, "status">): boolean {
  return block.status === "planned";
}

/**
 * Whether the block is unanswered: still `planned` on the server, but its own
 * end has passed. The grids render it with the dashed/dim styling and the tick
 * still completes it; nothing is ever stored for it.
 *
 * Strictly `<` keeps a block unanswered at the exact instant it ends.
 */
export function isUnanswered(
  block: Pick<TimeBlockOut, "status" | "ends_at">,
  now: Date = new Date(),
): boolean {
  if (block.status !== "planned") return false;
  if (!block.ends_at) return false;
  const endsAt = new Date(block.ends_at).getTime();
  return Number.isFinite(endsAt) && endsAt < now.getTime();
}

/**
 * The end of a block's visible span. A running block is linear: it has no
 * persisted end yet, so its span runs to `now`; every other block uses its
 * stored end, falling back to its start for an all-day/open-ended block.
 */
export function blockEnd(
  block: Pick<TimeBlockOut, "status" | "starts_at" | "ends_at">,
  now: Date,
): string {
  if (isRunning(block)) return now.toISOString();
  return block.ends_at ?? block.starts_at;
}
