/**
 * The shared recurrence vocabulary used by every repeat surface in the product:
 * the Planner's slot series and the task repeat rule on an internal series
 * anchor. Both domains store the same rule shape, so its input/read types live
 * here rather than in either domain's module.
 *
 * A rule has a **cadence**: `date_set` (the default; it names days and derives
 * occurrences) or `quota` ("N times a week, any day"; it names no day and
 * derives nothing — see `backend/app/domains/tasks/quota.py`). Cadence is
 * optional in the input shape so every pre-quota rule stays valid unchanged.
 */

export type RecurrenceFreq = "daily" | "weekly" | "monthly";

/** `date_set` names dates; `quota` is "N times a week, any day". */
export type RecurrenceCadence = "date_set" | "quota";

/**
 * A quota's period: the Monday-anchored local week or the local calendar month.
 * Both are derived spans on the same anchor; a quota still names no day.
 */
export type QuotaPeriod = "week" | "month";

/** 0 = Monday … 6 = Sunday, matching the backend `dow_mask`. */
export type WeekdayIndex = 0 | 1 | 2 | 3 | 4 | 5 | 6;

export interface RecurrenceInput {
  /** Absent means the default fixed-date rule (`date_set`). */
  cadence?: RecurrenceCadence;
  /** Quota only: the period the target counts within. */
  period?: QuotaPeriod | null;
  /** Quota only: how many completions the period needs (1…7 week, 1…31 month). */
  target_count?: number | null;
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
 * cadence/frequency are omitted entirely: the task API rejects a weekday mask on
 * a daily rule and rejects `weekdays`/`month_day` on a quota, which is why this
 * is not the full `RecurrenceInput`. A quota payload carries only
 * `cadence`/`period`/`target_count` (plus an optional end), never `freq` or
 * `interval`; a date-set payload keeps the pre-quota shape exactly.
 */
export interface RecurrenceWireInput {
  cadence?: RecurrenceCadence;
  period?: QuotaPeriod;
  target_count?: number;
  freq?: RecurrenceFreq;
  interval?: number;
  weekdays?: number[];
  month_day?: number;
  until?: string | null;
  count?: number | null;
}
