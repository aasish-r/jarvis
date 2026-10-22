import type { SlotStatus, TimeBlockOut } from "../types/planner";

/**
 * The one rules table for planner slot status.
 *
 * A slot's status is the only thing that decides which actions a renderer may
 * offer. The Workspace (GridBlock, TimeGrid), the day-calendar Pane
 * (PaneDayGrid), the slot editor, the Planner page, the drag hook and the
 * session-resolution Pane all ask this module instead of re-deriving
 * `status === "..."`, so the two grids cannot drift again.
 *
 * Decisions recorded here:
 *
 * - **The Pane's stricter rule wins.** A `cancelled` slot may not be moved or
 *   resized. It used to stay draggable in the Workspace while the Pane refused
 *   it; `canDrag` is false for both now. It can still be opened and removed.
 * - **A done slot can be reopened.** `canReopen` is the Pane's existing
 *   `done -> planned` toggle, not the Workspace's disabled "Done" button.
 * - **Completion is `planned -> done` only.** A `missed` slot can be marked
 *   done when the user corrects the auto-miss sweep, but that is a resolution,
 *   not a completion.
 * - **`canResolve` = `planned` or `missed` and the block has ended.** The day
 *   has finished asking about an ended block. `in_progress` belongs to Finish,
 *   a done/cancelled block is already resolved, and strict `<` keeps a block
 *   unresolved at the exact instant it ends.
 *
 * The transitions are the legal manual edges the backend supports; they are
 * deliberately a table rather than a chain, because `done` reaches back to
 * `planned` and `missed` can be corrected to `done`.
 */
export const SLOT_STATUS_TRANSITIONS: Record<
  SlotStatus,
  readonly SlotStatus[]
> = {
  planned: ["in_progress", "done", "missed", "cancelled"],
  in_progress: ["done"],
  done: ["planned"],
  missed: ["done"],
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
  missed: "Missed",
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
 * Whether the day has an outcome for the block: it was marked done or missed.
 * A cancellation is a terminal state but not an outcome.
 */
export function hasOutcome(block: Pick<TimeBlockOut, "status">): boolean {
  return block.status === "done" || block.status === "missed";
}

/**
 * Whether the day is done asking about the block. Done and missed blocks have
 * an outcome; a cancelled block is terminal too. `in_progress` is not resolved
 * (Finish owns it), and `planned` still waits on the user.
 */
export function isResolved(block: Pick<TimeBlockOut, "status">): boolean {
  return hasOutcome(block) || isCancelled(block);
}

/** Whether a planned block can be marked done. */
export function canComplete(block: Pick<TimeBlockOut, "status">): boolean {
  return block.status === "planned";
}

/** Whether a done block can be reopened to planned. */
export function canReopen(block: Pick<TimeBlockOut, "status">): boolean {
  return block.status === "done";
}

/**
 * Whether the block may be moved or resized. Both rewrite the slot's time span,
 * so a running timer (Finish owns it) and a cancelled slot (terminal) are out.
 */
export function canDrag(block: Pick<TimeBlockOut, "status">): boolean {
  return !isRunning(block) && !isCancelled(block);
}

/**
 * Whether the slot editor or detail popover may be opened. Every status except
 * the running timer can be inspected; in particular a cancelled slot can still
 * be opened and removed.
 */
export function canEdit(block: Pick<TimeBlockOut, "status">): boolean {
  return !isRunning(block);
}

/**
 * Whether the end-of-slot resolution sheet may be offered. Only a planned or
 * missed block whose own end has passed; see the module docstring for the rule.
 */
export function canResolve(
  block: Pick<TimeBlockOut, "status" | "ends_at">,
  now: Date = new Date(),
): boolean {
  if (block.status !== "planned" && block.status !== "missed") return false;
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
