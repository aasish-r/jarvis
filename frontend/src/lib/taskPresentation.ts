import { formatShortDay, todayLocalIso } from "./dates";
import { taskStatusLabel } from "./taskStatus";

/**
 * The task fields these presentation rules read. Every field is optional so a
 * full `TaskResponse` and the lighter View Component payloads can all cross
 * this seam.
 */
export interface TaskPresentationInput {
  status?: string | null;
  priority?: number | null;
  ai_reasoning?: string | null;
  scheduled_date?: string | null;
  estimated_minutes?: number | null;
  goal_id?: string | null;
  effort_level?: string | null;
  effort_category?: string | null;
  comment_count?: number | null;
  /** The human cadence for a recurring occurrence, e.g. `Daily`; null otherwise. */
  repeat_label?: string | null;
  /** The read-only series identity; null for a one-off task. */
  series_id?: string | null;
  /** True only for a system-skipped (Missed) occurrence. */
  missed?: boolean | null;
}

/**
 * The quiet label a Missed (system-skipped) occurrence shows. Never red, never
 * counted, never shaming: the product witnesses the day, it does not score it.
 */
export const MISSED_LABEL = "Missed";

/**
 * The one muted detail line a Missed occurrence shows in its detail/history.
 * The wording stays factual — no "overdue", no guilt, no streak language.
 */
export const MISSED_DETAIL_LABEL = "Missed · no entry within 2 days";

/**
 * The quiet repeat badge text ("↻ Daily", "↻ Mon, Wed, Fri"), or null when the
 * row does not repeat. Renderers share this so web, board and Assistant agree.
 */
export function repeatBadgeLabel(task: {
  repeat_label?: string | null;
}): string | null {
  return task.repeat_label ? `↻ ${task.repeat_label}` : null;
}

/** A row's day token: the quiet visible copy and its accessible name. */
export interface OccurrenceDayToken {
  label: string;
  ariaLabel: string;
}

/**
 * The occurrence's own day token (`Tue, Oct 27`), or null for a one-off task.
 *
 * Keyed on the read-only series identity rather than the cadence label: a row
 * whose repeat was removed still comes from a series, its copies still need
 * telling apart, and the server's reminder title is composed from the same
 * provenance. Derived from the stored scheduled date, so deferring the
 * occurrence moves the shown day and the authored title is never rewritten.
 */
export function occurrenceDayToken(task: {
  series_id?: string | null;
  scheduled_date?: string | null;
}): OccurrenceDayToken | null {
  if (!task.series_id || !task.scheduled_date) return null;
  const label = formatShortDay(task.scheduled_date);
  return { label, ariaLabel: `Occurrence on ${label}` };
}

export type TaskBorderWeight = "thin" | "thick";

export interface OverdueOptions {
  /** The user's local today. Defaults to the current day. */
  today?: string;
  /**
   * The board column the task is rendered in. The board only marks the
   * `scheduled` column overdue; any other column returns false. Omit for a
   * pure date check.
   */
  column?: string;
}

/**
 * A task is overdue when its scheduled date is strictly before today. The board
 * scopes this to the `scheduled` column.
 */
export function isOverdue(
  task: Pick<TaskPresentationInput, "scheduled_date">,
  options: OverdueOptions = {},
): boolean {
  const { today = todayLocalIso(), column } = options;
  if (column !== undefined && column !== "scheduled") return false;
  return task.scheduled_date != null && task.scheduled_date < today;
}

export interface TaskBorderOptions {
  /**
   * `thick` (3px) is the day/backlog card; `thin` (2px) is the board card.
   * Defaults to `thick`.
   */
  weight?: TaskBorderWeight;
  /** Whether the task is overdue. Compute with `isOverdue`. */
  overdue?: boolean;
}

/**
 * The left-edge decoration for a task card. Overdue and high-priority tasks get
 * a red edge; AI-suggested tasks get a gold edge (and the edit background on
 * the thick card). Ordinary tasks get no edge.
 */
export function taskBorder(
  task: TaskPresentationInput,
  options: TaskBorderOptions = {},
): string {
  const { weight = "thick", overdue = false } = options;
  const edge = weight === "thin" ? "border-l-2" : "border-l-[3px]";

  if (overdue) return `${edge} border-l-accent-red`;
  if ((task.priority ?? Number.POSITIVE_INFINITY) <= 2) {
    return `${edge} border-l-accent-red`;
  }
  if (task.ai_reasoning != null) {
    return weight === "thick"
      ? `${edge} border-l-accent-umber bg-bg-edit`
      : `${edge} border-l-accent-umber`;
  }
  return "";
}

export type TaskBadgeId =
  | "priority"
  | "goal"
  | "repeat"
  | "effort"
  | "estimate"
  | "comments"
  | "status"
  | "missed";

export interface TaskBadge {
  id: TaskBadgeId;
  label: string;
  ariaLabel?: string;
}

export interface TaskBadgeOptions {
  /** Restrict the output to these badges. Defaults to every applicable one. */
  include?: readonly TaskBadgeId[];
  /**
   * How the priority badge behaves: `extremes` (cards) shows it only at
   * priority <= 2 or >= 4; `always` (board) shows it at any priority.
   * Defaults to `extremes`.
   */
  priority?: "extremes" | "always";
}

/**
 * The badges a task card should render, in display order. This owns *which*
 * badges apply and their copy; each renderer maps a badge id to its own classes.
 */
export function taskBadges(
  task: TaskPresentationInput,
  options: TaskBadgeOptions = {},
): TaskBadge[] {
  const { include, priority = "extremes" } = options;
  const includeBadge = (id: TaskBadgeId) => !include || include.includes(id);
  const badges: TaskBadge[] = [];

  if (
    includeBadge("priority") &&
    typeof task.priority === "number" &&
    (priority === "always" || task.priority <= 2 || task.priority >= 4)
  ) {
    badges.push({
      id: "priority",
      label: `P${task.priority}`,
    });
  }

  if (includeBadge("goal") && task.goal_id) {
    badges.push({ id: "goal", label: "↳ goal" });
  }

  const repeat = repeatBadgeLabel(task);
  if (includeBadge("repeat") && repeat) {
    badges.push({
      id: "repeat",
      label: repeat,
      ariaLabel: `Repeats ${task.repeat_label}`,
    });
  }

  if (includeBadge("effort") && task.effort_level && task.effort_category) {
    badges.push({
      id: "effort",
      label: `${task.effort_level} · ${task.effort_category}`,
    });
  }

  if (includeBadge("estimate") && typeof task.estimated_minutes === "number") {
    badges.push({
      id: "estimate",
      label: `~${task.estimated_minutes}m`,
    });
  }

  if (includeBadge("comments") && (task.comment_count ?? 0) > 0) {
    badges.push({
      id: "comments",
      label: `💬 ${task.comment_count}`,
      ariaLabel: `${task.comment_count} comments`,
    });
  }

  if (includeBadge("status") && task.status) {
    badges.push({
      id: "status",
      label: taskStatusLabel(task.status),
    });
  }

  if (includeBadge("missed") && task.missed === true) {
    badges.push({ id: "missed", label: MISSED_LABEL });
  }

  return badges;
}
