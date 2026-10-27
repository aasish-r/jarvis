import type {
  QuotaPeriod,
  RecurrenceFreq,
  RecurrenceInput,
  RecurrenceWireInput,
} from "../types/recurrence";

/** 0 = Monday … 6 = Sunday, matching the backend `dow_mask`. */
export const WEEKDAY_ABBR = [
  "Mon",
  "Tue",
  "Wed",
  "Thu",
  "Fri",
  "Sat",
  "Sun",
] as const;
export const WEEKDAY_LETTER = ["M", "T", "W", "T", "F", "S", "S"] as const;

/** The Weekday preset: weekly on Mon–Fri. */
export const WEEKDAY_PRESET = [0, 1, 2, 3, 4];

/** A weekly quota's target bounds (a week cannot hold more than 7 days). */
export const MIN_QUOTA_TARGET = 1;
export const MAX_QUOTA_TARGET = 7;
export const DEFAULT_QUOTA_TARGET = 3;
/** The quota period v1 ships: the Monday-anchored local week. */
export const QUOTA_PERIOD_WEEK: QuotaPeriod = "week";

export function weekdayIndex(isoDate: string): number {
  const date = new Date(`${isoDate}T00:00:00`);
  const jsDay = date.getDay(); // 0 = Sunday … 6 = Saturday
  return (jsDay + 6) % 7;
}

export function dayOfMonth(isoDate: string): number {
  const day = Number(isoDate.slice(8, 10));
  return Number.isFinite(day) && day > 0 ? day : 1;
}

export function defaultRecurrence(startDate?: string): RecurrenceInput {
  return {
    freq: "weekly",
    interval: 1,
    weekdays: startDate ? [weekdayIndex(startDate)] : [],
    month_day: null,
    until: null,
    count: null,
  };
}

/** Whether this rule is a quota ("N times a week, any day") rather than a date set. */
export function isQuotaRule(rule: RecurrenceInput | null | undefined): boolean {
  return rule?.cadence === "quota";
}

/** A quota target clamped to the valid weekly range, defaulting to 3. */
export function quotaTarget(rule: RecurrenceInput): number {
  const target = rule.target_count;
  if (
    typeof target === "number" &&
    Number.isInteger(target) &&
    target >= MIN_QUOTA_TARGET &&
    target <= MAX_QUOTA_TARGET
  ) {
    return target;
  }
  return DEFAULT_QUOTA_TARGET;
}

/** Switch a rule to the quota cadence, keeping a valid target (default 3). */
export function changeToQuota(rule: RecurrenceInput): RecurrenceInput {
  return normalizeRecurrence({
    ...rule,
    cadence: "quota",
    period: QUOTA_PERIOD_WEEK,
    target_count: quotaTarget(rule),
    weekdays: [],
    month_day: null,
  });
}

/** Set a quota's target, clamped to 1…7. The cadence stays `quota`. */
export function withQuotaTarget(
  rule: RecurrenceInput,
  target: number,
): RecurrenceInput {
  const clamped = Math.min(
    MAX_QUOTA_TARGET,
    Math.max(
      MIN_QUOTA_TARGET,
      Number.isFinite(target) ? Math.round(target) : 1,
    ),
  );
  return normalizeRecurrence({
    ...rule,
    cadence: "quota",
    period: QUOTA_PERIOD_WEEK,
    target_count: clamped,
  });
}

/** Keep only the fields that apply to the chosen cadence/frequency. */
export function normalizeRecurrence(rule: RecurrenceInput): RecurrenceInput {
  if (isQuotaRule(rule)) {
    // A quota names no day: the weekday mask and month day are always absent,
    // and the interval grid does not apply (the period is a week).
    return {
      cadence: "quota",
      period: QUOTA_PERIOD_WEEK,
      target_count: quotaTarget(rule),
      freq: rule.freq,
      interval: 1,
      weekdays: [],
      month_day: null,
      until: rule.until,
      count: rule.count,
    };
  }
  const weekdays = Array.from(new Set(rule.weekdays))
    .filter((day) => day >= 0 && day <= 6)
    .sort((a, b) => a - b);
  // Date-set rules never carry quota fields; omitting them keeps every pre-quota
  // rule (and its wire payload) byte-identical.
  return {
    freq: rule.freq,
    interval: rule.interval,
    weekdays: rule.freq === "weekly" ? weekdays : [],
    month_day: rule.freq === "monthly" ? (rule.month_day ?? 1) : null,
    until: rule.until,
    count: rule.count,
  };
}

/** Whether two rules mean the same schedule, after frequency normalization. */
export function recurrenceEquals(
  a: RecurrenceInput | null,
  b: RecurrenceInput | null,
): boolean {
  if (a === null || b === null) return a === b;
  const leftQuota = isQuotaRule(a);
  const rightQuota = isQuotaRule(b);
  if (leftQuota || rightQuota) {
    if (leftQuota !== rightQuota) return false;
    const left = normalizeRecurrence(a);
    const right = normalizeRecurrence(b);
    return (
      left.target_count === right.target_count &&
      left.until === right.until &&
      left.count === right.count
    );
  }
  const left = normalizeRecurrence(a);
  const right = normalizeRecurrence(b);
  return (
    left.freq === right.freq &&
    left.interval === right.interval &&
    left.month_day === right.month_day &&
    left.until === right.until &&
    left.count === right.count &&
    left.weekdays.length === right.weekdays.length &&
    left.weekdays.every((day, index) => day === right.weekdays[index])
  );
}

export function isWeekdayPreset(rule: RecurrenceInput): boolean {
  return (
    rule.freq === "weekly" &&
    rule.interval === 1 &&
    rule.weekdays.length === 5 &&
    WEEKDAY_PRESET.every((day) => rule.weekdays.includes(day))
  );
}

function ordinal(value: number): string {
  const mod100 = value % 100;
  if (mod100 >= 11 && mod100 <= 13) return `${value}th`;
  switch (value % 10) {
    case 1:
      return `${value}st`;
    case 2:
      return `${value}nd`;
    case 3:
      return `${value}rd`;
    default:
      return `${value}th`;
  }
}

export function cadenceLabel(rule: RecurrenceInput): string {
  if (isQuotaRule(rule)) {
    const target = quotaTarget(rule);
    return `${target} time${target === 1 ? "" : "s"} a week`;
  }
  const every = Math.max(1, rule.interval);
  if (rule.freq === "daily") {
    return every === 1 ? "Every day" : `Every ${every} days`;
  }
  if (rule.freq === "monthly") {
    const day = rule.month_day ?? 1;
    return every === 1
      ? `Monthly on the ${ordinal(day)}`
      : `Every ${every} months on the ${ordinal(day)}`;
  }
  // weekly
  if (isWeekdayPreset(rule)) return "Weekdays";
  if (every === 1 && rule.weekdays.length === 7) return "Every day";
  if (every > 1) return `Every ${every} weeks`;
  if (rule.weekdays.length === 0) return "Weekly";
  return rule.weekdays
    .slice()
    .sort((a, b) => a - b)
    .map((day) => WEEKDAY_ABBR[day])
    .join(", ");
}

/**
 * The human label for a repeat: the server's `repeat_label` when the payload
 * carries one (it is the single source of the cadence wording, including a
 * quota's "3 times a week"), else the locally derived cadence label.
 */
export function repeatDisplayLabel(
  rule: RecurrenceInput | null | undefined,
  repeatLabel?: string | null,
): string | null {
  if (repeatLabel) return repeatLabel;
  return rule ? cadenceLabel(rule) : null;
}

/**
 * The line a fresh quota create lands on: how many days this week's target asks
 * for and how many are still open. A new quota has no completions, so left ==
 * target. Mirrors the backend's `QuotaStatus.progress_label` wording.
 */
export function quotaLandingLabel(target: number): string {
  const count = Math.min(MAX_QUOTA_TARGET, Math.max(MIN_QUOTA_TARGET, target));
  const days = count === 1 ? "day" : "days";
  return `Any ${count} ${days} this week · ${count} left`;
}

export type RecurrenceEndMode = "never" | "on" | "after";

export function recurrenceEndMode(rule: RecurrenceInput): RecurrenceEndMode {
  if (rule.until) return "on";
  if (rule.count !== null) return "after";
  return "never";
}

export function validateRecurrence(rule: RecurrenceInput): string | null {
  if (isQuotaRule(rule)) {
    const target = rule.target_count;
    if (
      typeof target !== "number" ||
      !Number.isInteger(target) ||
      target < MIN_QUOTA_TARGET ||
      target > MAX_QUOTA_TARGET
    ) {
      return "Pick between 1 and 7 times a week.";
    }
  } else {
    if (
      !Number.isInteger(rule.interval) ||
      rule.interval < 1 ||
      rule.interval > 52
    ) {
      return "Repeat interval must be between 1 and 52.";
    }
    if (rule.freq === "weekly" && rule.weekdays.length === 0) {
      return "Pick at least one weekday.";
    }
    if (
      rule.freq === "monthly" &&
      (rule.month_day === null ||
        !Number.isInteger(rule.month_day) ||
        rule.month_day < 1 ||
        rule.month_day > 31)
    ) {
      return "Pick a day of the month (1–31).";
    }
  }
  if (
    rule.count !== null &&
    (!Number.isInteger(rule.count) || rule.count < 1)
  ) {
    return "Ends after at least one time.";
  }
  return null;
}

export function changeFrequency(
  rule: RecurrenceInput,
  freq: RecurrenceFreq,
  startDate?: string,
): RecurrenceInput {
  // Choosing a frequency always leaves the quota cadence: a quota has no
  // frequency, and the user's gesture is "these are the fixed days now".
  if (freq === "daily") {
    return normalizeRecurrence({
      ...rule,
      cadence: undefined,
      period: undefined,
      target_count: undefined,
      freq,
      weekdays: [],
      month_day: null,
    });
  }
  if (freq === "monthly") {
    const monthDay = rule.month_day ?? (startDate ? dayOfMonth(startDate) : 1);
    return normalizeRecurrence({
      ...rule,
      cadence: undefined,
      period: undefined,
      target_count: undefined,
      freq,
      month_day: monthDay,
      weekdays: [],
    });
  }
  const weekdays =
    rule.weekdays.length > 0
      ? rule.weekdays
      : startDate
        ? [weekdayIndex(startDate)]
        : [];
  return normalizeRecurrence({
    ...rule,
    cadence: undefined,
    period: undefined,
    target_count: undefined,
    freq,
    weekdays,
    month_day: null,
  });
}

/**
 * The rule a repeat editor starts from when opening a read rule. Picks only the
 * editable fields, dropping the read-only anchor dates.
 */
export function recurrenceEditorInput(rule: RecurrenceInput): RecurrenceInput {
  if (isQuotaRule(rule)) {
    // The quota echo carries cadence/period/target; a date-set echo may also
    // carry `cadence: "date_set"`, which the editor drops (it is the default).
    return normalizeRecurrence(rule);
  }
  return {
    freq: rule.freq,
    interval: rule.interval,
    weekdays: [...rule.weekdays],
    month_day: rule.month_day,
    until: rule.until,
    count: rule.count,
  };
}

/**
 * The repeat payload a task create/update sends. The task API validates the
 * rule strictly (`daily`/`monthly` must not carry a weekday mask, `weekly` must
 * carry at least one, and a quota must carry neither a weekday mask nor a day),
 * so only the fields that apply to the cadence are sent; an unset end is the
 * absence of both `until` and `count`.
 */
export function taskRepeatPayload(rule: RecurrenceInput): RecurrenceWireInput {
  const normalized = normalizeRecurrence(rule);
  if (isQuotaRule(normalized)) {
    const payload: RecurrenceWireInput = {
      cadence: "quota",
      period: QUOTA_PERIOD_WEEK,
      target_count: quotaTarget(normalized),
    };
    if (normalized.until) payload.until = normalized.until;
    if (normalized.count !== null) payload.count = normalized.count;
    return payload;
  }
  const payload: RecurrenceWireInput = {
    freq: normalized.freq,
    interval: normalized.interval,
  };
  if (normalized.freq === "weekly") payload.weekdays = normalized.weekdays;
  if (normalized.freq === "monthly" && normalized.month_day !== null) {
    payload.month_day = normalized.month_day;
  }
  if (normalized.until) payload.until = normalized.until;
  if (normalized.count !== null) payload.count = normalized.count;
  return payload;
}
