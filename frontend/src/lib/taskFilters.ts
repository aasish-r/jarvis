import type { TaskFilter } from "../types/tasks";
import { addDays } from "./dates";

/** A due-window shortcut, expanded to `due_before`/`due_after`/`unscheduled`. */
export type DuePreset = "overdue" | "today" | "this-week" | "unscheduled";

export const DUE_PRESET_LABELS: Record<DuePreset, string> = {
  overdue: "Due: Overdue",
  today: "Due: Today",
  "this-week": "Due: This week",
  unscheduled: "No date",
};

export const DUE_PRESETS = Object.keys(DUE_PRESET_LABELS) as DuePreset[];

/** Parse a URL `due` value, ignoring anything that is not a known preset. */
export function parseDuePreset(value: string | null): DuePreset | null {
  return value !== null && value in DUE_PRESET_LABELS
    ? (value as DuePreset)
    : null;
}

/** A short, local label for a parsed window bound, e.g. `Oct 1`. */
export function formatFilterBound(iso: string): string {
  return new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
}

/**
 * Expand a due-window shortcut into the server's half-open window:
 * `[due_after, due_before)` over the user's local dates. `unscheduled` opts out
 * of the window entirely. `weekStart` is the local Monday of the current week.
 */
export function duePresetFilter(
  preset: DuePreset,
  today: string,
  weekStart: string,
): TaskFilter {
  switch (preset) {
    case "overdue":
      return { due_before: today };
    case "today":
      return { due_after: today, due_before: addDays(today, 1) };
    case "this-week":
      return { due_after: today, due_before: addDays(weekStart, 7) };
    case "unscheduled":
      return { unscheduled: true };
  }
}

/** A scheduled-window shortcut, expanded to `scheduled_before`/`scheduled_after`. */
export type ScheduledPreset = "today" | "this-week";

export const SCHEDULED_PRESET_LABELS: Record<ScheduledPreset, string> = {
  today: "Scheduled: Today",
  "this-week": "Scheduled: This week",
};

export const SCHEDULED_PRESETS = Object.keys(
  SCHEDULED_PRESET_LABELS,
) as ScheduledPreset[];

/** Parse a URL `scheduled` value, ignoring anything that is not a known preset. */
export function parseScheduledPreset(
  value: string | null,
): ScheduledPreset | null {
  return value !== null && value in SCHEDULED_PRESET_LABELS
    ? (value as ScheduledPreset)
    : null;
}

/**
 * Expand a scheduled-window shortcut into the server's half-open window
 * `[scheduled_after, scheduled_before)` over the user's local dates. `weekStart`
 * is the local Monday of the current week.
 */
export function scheduledPresetFilter(
  preset: ScheduledPreset,
  today: string,
  weekStart: string,
): TaskFilter {
  switch (preset) {
    case "today":
      return { scheduled_after: today, scheduled_before: addDays(today, 1) };
    case "this-week":
      return {
        scheduled_after: today,
        scheduled_before: addDays(weekStart, 7),
      };
  }
}
