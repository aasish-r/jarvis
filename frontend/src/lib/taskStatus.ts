import type { BoardStatus } from "../types/tasks";

/**
 * The legal manual status transitions for a task, keyed by its current status.
 *
 * `pending_review` is a staging state: nothing may move *into* it, and it only
 * exits to `confirmed` or `skipped`. Every other status may move to any other
 * status except `pending_review`. `canTransition` adds the self-transition ban
 * on top of this table.
 */
export const TASK_STATUS_TRANSITIONS: Record<
  BoardStatus,
  readonly BoardStatus[]
> = {
  pending_review: ["confirmed", "skipped"],
  confirmed: ["scheduled", "in_progress", "done", "skipped"],
  scheduled: ["confirmed", "in_progress", "done", "skipped"],
  in_progress: ["confirmed", "scheduled", "done", "skipped"],
  done: ["confirmed", "scheduled", "in_progress", "skipped"],
  skipped: ["confirmed", "scheduled", "in_progress", "done"],
};

/** Every board status, in lifecycle order. */
export const TASK_STATUSES = Object.keys(
  TASK_STATUS_TRANSITIONS,
) as BoardStatus[];

/** Display label for each status. */
export const TASK_STATUS_LABELS: Record<BoardStatus, string> = {
  pending_review: "Pending review",
  confirmed: "Confirmed",
  scheduled: "Scheduled",
  in_progress: "In progress",
  done: "Done",
  skipped: "Skipped",
};

const TERMINAL_STATUSES = new Set<string>(["done", "skipped"]);

/** Whether a manual move from `from` to `to` is allowed. */
export function canTransition(from: BoardStatus, to: BoardStatus): boolean {
  if (from === to) return false;
  return TASK_STATUS_TRANSITIONS[from].includes(to);
}

/**
 * The status a terminal task returns to when reopened. Reaching back to
 * `scheduled` requires a date; without one the task lands in `confirmed`, the
 * only other valid "open" state.
 */
export function reactivateStatus(task: {
  scheduled_date?: string | null;
}): "scheduled" | "confirmed" {
  return task.scheduled_date ? "scheduled" : "confirmed";
}

/** A human label for any status string, humanizing unknown values. */
export function taskStatusLabel(status: string): string {
  return TASK_STATUS_LABELS[status as BoardStatus] ?? status.replace(/_/g, " ");
}

/** Whether a status ends a task's life: `done` or `skipped`. */
export function isTerminalStatus(status: string): boolean {
  return TERMINAL_STATUSES.has(status);
}
