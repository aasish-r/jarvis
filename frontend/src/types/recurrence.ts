/**
 * The shared recurrence vocabulary used by every repeat surface in the product:
 * the Planner's slot series and the task repeat rule on an internal series
 * anchor. Both domains store the same rule shape, so its input/read types live
 * here rather than in either domain's module.
 */

export type RecurrenceFreq = "daily" | "weekly" | "monthly";

/** 0 = Monday … 6 = Sunday, matching the backend `dow_mask`. */
export type WeekdayIndex = 0 | 1 | 2 | 3 | 4 | 5 | 6;

export interface RecurrenceInput {
  freq: RecurrenceFreq;
  interval: number;
  weekdays: number[];
  month_day: number | null;
  until: string | null;
  count: number | null;
}

/** The rule echoed back on a materialized occurrence or occurrence task. */
export interface RecurrenceOut extends RecurrenceInput {
  start_date?: string | null;
  end_date?: string | null;
}

/**
 * The wire shape a repeat write sends. Fields that do not apply to the chosen
 * frequency are omitted entirely (the task API rejects a weekday mask on a
 * daily rule), which is why this is not the full `RecurrenceInput`.
 */
export interface RecurrenceWireInput {
  freq: RecurrenceFreq;
  interval: number;
  weekdays?: number[];
  month_day?: number;
  until?: string | null;
  count?: number | null;
}
