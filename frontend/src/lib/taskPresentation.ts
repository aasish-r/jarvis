import type { ChipVariant } from "../ui";
import { todayLocalIso } from "./dates";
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
      ? `${edge} border-l-accent-gold bg-bg-edit`
      : `${edge} border-l-accent-gold`;
  }
  return "";
}

export type TaskBadgeId =
  | "priority"
  | "goal"
  | "effort"
  | "estimate"
  | "comments"
  | "status";

export interface TaskBadge {
  id: TaskBadgeId;
  label: string;
  variant: ChipVariant;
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
 * The badges a task card should render, in display order. Callers render each
 * with the `Chip` primitive using the badge's `variant`.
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
      variant: priority === "always" ? "neutral" : "danger",
    });
  }

  if (includeBadge("goal") && task.goal_id) {
    badges.push({ id: "goal", label: "↳ goal", variant: "gold" });
  }

  if (includeBadge("effort") && task.effort_level && task.effort_category) {
    badges.push({
      id: "effort",
      label: `${task.effort_level} · ${task.effort_category}`,
      variant: "neutral",
    });
  }

  if (includeBadge("estimate") && typeof task.estimated_minutes === "number") {
    badges.push({
      id: "estimate",
      label: `~${task.estimated_minutes}m`,
      variant: "neutral",
    });
  }

  if (includeBadge("comments") && (task.comment_count ?? 0) > 0) {
    badges.push({
      id: "comments",
      label: `💬 ${task.comment_count}`,
      variant: "plain",
      ariaLabel: `${task.comment_count} comments`,
    });
  }

  if (includeBadge("status") && task.status) {
    badges.push({
      id: "status",
      label: taskStatusLabel(task.status),
      variant: "neutral",
    });
  }

  return badges;
}
