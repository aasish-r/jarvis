import type {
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

/** Keep only the fields that apply to the chosen frequency. */
export function normalizeRecurrence(rule: RecurrenceInput): RecurrenceInput {
  const weekdays = Array.from(new Set(rule.weekdays))
    .filter((day) => day >= 0 && day <= 6)
    .sort((a, b) => a - b);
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

export type RecurrenceEndMode = "never" | "on" | "after";

export function recurrenceEndMode(rule: RecurrenceInput): RecurrenceEndMode {
  if (rule.until) return "on";
  if (rule.count !== null) return "after";
  return "never";
}

export function validateRecurrence(rule: RecurrenceInput): string | null {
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
  if (freq === "daily") {
    return normalizeRecurrence({
      ...rule,
      freq,
      weekdays: [],
      month_day: null,
    });
  }
  if (freq === "monthly") {
    const monthDay = rule.month_day ?? (startDate ? dayOfMonth(startDate) : 1);
    return normalizeRecurrence({
      ...rule,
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
  return normalizeRecurrence({ ...rule, freq, weekdays, month_day: null });
}

/**
 * The rule a repeat editor starts from when opening a read rule. Picks only the
 * editable fields, dropping the read-only anchor dates.
 */
export function recurrenceEditorInput(rule: RecurrenceInput): RecurrenceInput {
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
 * carry at least one), so only the fields that apply to the frequency are sent;
 * an unset end is the absence of both `until` and `count`.
 */
export function taskRepeatPayload(rule: RecurrenceInput): RecurrenceWireInput {
  const normalized = normalizeRecurrence(rule);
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
