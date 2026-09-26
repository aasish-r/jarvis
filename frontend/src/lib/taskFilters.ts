import { addDays } from "./dates";

/**
 * A date-window preset a Due/Scheduled range control renders. The shape mirrors
 * `DateRange` (`after` inclusive, `before` exclusive) so it can be handed
 * straight to the `DateRangePicker`.
 */
export interface TaskDatePreset {
  id: string;
  label: string;
  after: string | null;
  before: string | null;
}

/**
 * The sentinel `after` the Scheduled "Unscheduled" preset carries. The picker
 * speaks only in half-open date windows, so the page recognises this value and
 * writes `unscheduled=true` instead of a window.
 */
export const UNSCHEDULED_PRESET = "__unscheduled__";

/** A short, local label for a parsed window bound, e.g. `Oct 1`. */
export function formatFilterBound(iso: string): string {
  return new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
}

/**
 * The removable chip label for one Due/Scheduled window, e.g. `Due Sep 21 –
 * Sep 27`. Single-day and open-ended windows collapse to a shorter form.
 */
export function rangeFilterLabel(
  prefix: string,
  after: string | null,
  before: string | null,
): string {
  if (after && before) {
    const end = addDays(before, -1);
    return after === end
      ? `${prefix} ${formatFilterBound(after)}`
      : `${prefix} ${formatFilterBound(after)} – ${formatFilterBound(end)}`;
  }
  if (before) return `${prefix} before ${formatFilterBound(before)}`;
  if (after) return `${prefix} from ${formatFilterBound(after)}`;
  return prefix;
}

/**
 * The Due presets, resolved against the user's local clock. `weekStart` is the
 * local Monday of the current week.
 */
export function duePresets(today: string, weekStart: string): TaskDatePreset[] {
  return [
    { id: "overdue", label: "Overdue", after: null, before: today },
    {
      id: "today",
      label: "Due today",
      after: today,
      before: addDays(today, 1),
    },
    {
      id: "this-week",
      label: "This week",
      after: weekStart,
      before: addDays(weekStart, 7),
    },
    {
      id: "next-7-days",
      label: "Next 7 days",
      after: today,
      before: addDays(today, 7),
    },
  ];
}

/**
 * The Scheduled presets. `Unscheduled` lives here (not under Due) because it is
 * about the scheduled date; it is the one preset that writes a flag rather than
 * a window.
 */
export function scheduledPresets(
  today: string,
  weekStart: string,
): TaskDatePreset[] {
  return [
    {
      id: "today",
      label: "Today",
      after: today,
      before: addDays(today, 1),
    },
    {
      id: "this-week",
      label: "This week",
      after: weekStart,
      before: addDays(weekStart, 7),
    },
    {
      id: "next-week",
      label: "Next week",
      after: addDays(weekStart, 7),
      before: addDays(weekStart, 14),
    },
    {
      id: "unscheduled",
      label: "Unscheduled",
      after: UNSCHEDULED_PRESET,
      before: null,
    },
  ];
}
