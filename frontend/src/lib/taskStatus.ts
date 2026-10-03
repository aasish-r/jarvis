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

/** A legal status move a renderer may offer: the destination and its label. */
export interface TaskStatusMove {
  to: BoardStatus;
  label: string;
}

/**
 * The label for an action that moves a task to `to`. Kept beside the transition
 * table so a move's wording always names the status it actually reaches.
 */
export function taskStatusMoveLabel(to: BoardStatus): string {
  switch (to) {
    case "confirmed":
      return "Move to backlog";
    case "scheduled":
      return "Move to scheduled";
    case "in_progress":
      return "Move to in progress";
    case "done":
      return "Mark complete";
    case "skipped":
      return "Skip…";
    case "pending_review":
      return "Move to pending review";
  }
}

/**
 * The destination and label for reopening a terminal task. `reactivateStatus`
 * resolves the destination; the label follows it, so the two cannot drift.
 */
export function reactivateMove(task: { scheduled_date?: string | null }): {
  to: "scheduled" | "confirmed";
  label: string;
} {
  const to = reactivateStatus(task);
  return { to, label: taskStatusMoveLabel(to) };
}

/**
 * The status moves the task detail view's "Change status" menu offers, in
 * display order. Every destination is a legal `TASK_STATUS_TRANSITIONS` edge;
 * a terminal task's reopen edge collapses `confirmed`/`scheduled` into the one
 * destination `reactivateStatus` reaches, so a move is never labelled with a
 * status it does not reach.
 */
export function taskStatusMenuMoves(task: {
  status: BoardStatus;
  scheduled_date?: string | null;
}): TaskStatusMove[] {
  const move = (to: BoardStatus): TaskStatusMove => ({
    to,
    label: taskStatusMoveLabel(to),
  });

  switch (task.status) {
    case "scheduled":
      return [move("done"), move("skipped"), move("confirmed")];
    case "in_progress": {
      const to = reactivateStatus(task);
      return [{ to, label: taskStatusMoveLabel(to) }, move("skipped")];
    }
    case "confirmed":
      return [move("done"), move("skipped")];
    case "done":
      return [move("in_progress"), reactivateMove(task)];
    case "skipped": {
      const reopen = reactivateMove(task);
      // When reopen already lands in confirmed, a separate "Move to backlog"
      // would be the same move under a duplicate label.
      return reopen.to === "confirmed" ? [reopen] : [reopen, move("confirmed")];
    }
    case "pending_review":
      return [move("skipped")];
    default:
      return [];
  }
}

/** Whether a status ends a task's life: `done` or `skipped`. */
export function isTerminalStatus(status?: string | null): boolean {
  return status != null && TERMINAL_STATUSES.has(status);
}
