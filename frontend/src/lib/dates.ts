export function formatLocalDate(d: Date): string {
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function todayLocalIso(): string {
  return formatLocalDate(new Date());
}

/** `iso` shifted by `days`, staying on the local calendar. */
export function addDays(iso: string, days: number): string {
  const date = new Date(iso + "T12:00:00");
  date.setDate(date.getDate() + days);
  return formatLocalDate(date);
}

/** The Monday of the week containing `d`, at local midnight. */
export function getMonday(d: Date): Date {
  const day = d.getDay();
  const diff = d.getDate() - day + (day === 0 ? -6 : 1);
  return new Date(d.getFullYear(), d.getMonth(), diff);
}

/** The Monday of the week containing `iso`, as a local ISO date string. */
export function mondayOf(iso: string): string {
  return formatLocalDate(getMonday(new Date(iso + "T12:00:00")));
}

/**
 * Whether `value` is a real local calendar date in `YYYY-MM-DD` form. Rejects
 * both malformed strings and dates that roll over (for example `2026-02-30`).
 */
export function isValidIsoDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T12:00:00`);
  return !Number.isNaN(parsed.getTime()) && formatLocalDate(parsed) === value;
}

const DOW_INITIALS = ["M", "T", "W", "T", "F", "S", "S"];

/**
 * A friendly label for a Monday-first day-of-week mask (for example `MTWTF--`),
 * collapsing the common whole-week, weekday, and weekend masks.
 */
export function dowLabel(mask: string): string {
  if (mask === "MTWTFSS") return "every day";
  if (mask === "MTWTF--") return "weekdays";
  if (mask === "-----SS") return "weekends";

  const active: string[] = [];
  for (let i = 0; i < mask.length && i < DOW_INITIALS.length; i++) {
    if (mask[i] !== "-") active.push(DOW_INITIALS[i]);
  }
  return active.join(", ") || "no days";
}

function dayLabel(iso: string, weekday: "long" | "short"): string {
  return new Date(iso + "T12:00:00").toLocaleDateString("en-US", {
    weekday,
    month: "short",
    day: "numeric",
  });
}

function longDayLabel(iso: string): string {
  return dayLabel(iso, "long");
}

/**
 * The compact day label an occurrence names when it must tell its copies apart,
 * for example `Tue, Oct 27`. The short form of `formatDayHeading`'s label; the
 * server composes the same shape for a recurring reminder title (`_day_label`
 * in the tasks service), so the two runtimes share one label contract.
 */
export function formatShortDay(iso: string): string {
  return dayLabel(iso, "short");
}

export function formatDayHeading(selected: string, today: string): string {
  if (selected === today) return `Today · ${longDayLabel(selected)}`;
  const diff = Math.round(
    (new Date(today + "T12:00:00").getTime() -
      new Date(selected + "T12:00:00").getTime()) /
      86_400_000,
  );
  if (diff === 1) return `Yesterday · ${longDayLabel(selected)}`;
  if (diff >= 2 && diff <= 6)
    return `${longDayLabel(selected)} · ${diff} days ago`;
  return longDayLabel(selected);
}

/**
 * How long ago an ISO timestamp was — "just now", "5m ago", "2h ago", or a
 * local date for anything older than a day. A null timestamp is "never".
 */
export function formatRelative(iso: string | null): string {
  if (!iso) return "never";
  const ts = new Date(iso).getTime();
  const diff = Date.now() - ts;
  if (diff < 60_000) return "just now";
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)}m ago`;
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)}h ago`;
  return new Date(iso).toLocaleDateString();
}

/**
 * A short month-day label (`Nov 17`) for a date-only ISO string or a full
 * timestamp. A date-only value is read at local noon, so a deadline never
 * shifts to the previous day in a time zone behind UTC.
 */
export function formatMonthDay(value: string): string {
  const parsed = new Date(
    /^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T12:00:00` : value,
  );
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

/** "Thursday, 23 October" in the reader's locale, for the board header. */
export function formatBoardDate(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const date = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(date.getTime())) return null;
  const weekday = new Intl.DateTimeFormat("en-GB", {
    weekday: "long",
  }).format(date);
  const month = new Intl.DateTimeFormat("en-GB", { month: "long" }).format(
    date,
  );
  return `${weekday}, ${date.getDate()} ${month}`.toUpperCase();
}
