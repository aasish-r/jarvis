export const MONTHS = [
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

export const DOW = ["S", "M", "T", "W", "T", "F", "S"];

/** Parse YYYY-MM-DD as a local-tz date so day/weekday align with the user's day. */
export function parseLocalISODate(iso: string): Date {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, (m ?? 1) - 1, d ?? 1);
}

export function formatTooltipDate(iso: string): string {
  return parseLocalISODate(iso).toLocaleDateString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}

/** Round a raw axis step up to the nearest 1/2/5×10ⁿ. */
export function niceStep(raw: number, fallback = 1): number {
  if (raw <= 0) return fallback;
  const exp = Math.pow(10, Math.floor(Math.log10(raw)));
  const m = raw / exp;
  let nice: number;
  if (m < 1.5) nice = 1;
  else if (m < 3.5) nice = 2;
  else if (m < 7.5) nice = 5;
  else nice = 10;
  return nice * exp;
}

/**
 * Ticks that bracket [min, max]: the domain is snapped out to round step
 * boundaries and the ticks are returned alongside it. Used for the weight
 * scale, whose domain is padded around a min/max.
 */
export function tickValuesAround(
  min: number,
  max: number,
  count: number,
): { ticks: number[]; lo: number; hi: number } {
  const range = max - min || 1;
  const step = niceStep(range / Math.max(count, 1), 0.5);
  const lo = Math.floor(min / step) * step;
  const hi = Math.ceil(max / step) * step;
  const ticks: number[] = [];
  for (let v = lo; v <= hi + step / 2; v += step)
    ticks.push(Number(v.toFixed(2)));
  return { ticks, lo, hi };
}

/** Ticks from 0 to just above `max`; the snapped top is returned as `hi`. */
export function tickValuesFromZero(
  max: number,
  count: number,
): { ticks: number[]; hi: number } {
  const step = niceStep(max / Math.max(count, 1), 1);
  const ticks: number[] = [];
  for (let v = 0; v <= max + step / 2; v += step) ticks.push(v);
  return { ticks, hi: ticks[ticks.length - 1] ?? max };
}

/** Build an SVG path from parallel x/y coordinate arrays. */
export function toLinePath(xs: number[], ys: number[]): string {
  if (xs.length === 0) return "";
  return xs.map((x, i) => `${i === 0 ? "M" : "L"} ${x} ${ys[i]}`).join(" ");
}

/** Label interval for 7d/30d/90d windows (roughly weekly on the long ones). */
export function weeklyLabelStep(window: string): number {
  return window === "7d" ? 1 : window === "30d" ? 5 : window === "90d" ? 10 : 1;
}

/**
 * x-axis label for day tick charts: weekday initial in the 7d window,
 * day-of-month for the sparser long windows.
 */
export function dayTickLabel(date: string, window: string): string {
  const d = parseLocalISODate(date);
  if (window === "7d") return DOW[d.getDay()];
  return String(d.getDate());
}
