/** Minutes as "2h 15m"; never a bare number without its unit. */
export function minutesLabel(minutes: number): string {
  const whole = Math.round(minutes);
  if (whole < 60) return `${whole}m`;
  const hours = Math.floor(whole / 60);
  const rest = whole % 60;
  return rest ? `${hours}h ${rest}m` : `${hours}h`;
}

/** A signed change, "+20m" / "−3" / "no change"; null when there is nothing to compare. */
export function signed(
  change: number | null,
  format: (n: number) => string = (n) => String(n),
): string | null {
  if (change === null) return null;
  if (change === 0) return "no change";
  return `${change > 0 ? "+" : "−"}${format(Math.abs(change))}`;
}

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

/** "30 Nov" from an ISO day. */
export function dayMonth(iso: string): string {
  const [, month, day] = iso.split("-").map(Number);
  return `${day} ${MONTHS[month - 1]}`;
}

/** Monday = 0 … Sunday = 6 for an ISO day. */
export function weekdayIndex(iso: string): number {
  const dow = new Date(iso + "T12:00:00").getDay();
  return (dow + 6) % 7;
}

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** "7:05"-style clock text from a minute of the day. */
export function clock(minute: number): string {
  const h = Math.floor(minute / 60);
  const m = minute % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

/**
 * The axis top. The midline is labelled too, so the top stays even: both labels
 * are distinct whole numbers (an empty week reads 1 and 2, never 1 and 1).
 */
export function niceMax(value: number): number {
  if (value <= 2) return 2;
  if (value <= 4) return 4;
  const pow = 10 ** Math.floor(Math.log10(value));
  const step = value / pow <= 2 ? pow / 2 : value / pow <= 5 ? pow : pow * 2;
  const top = Math.ceil(value / step) * step;
  return top % 2 === 0 ? top : top + step;
}
