/**
 * Pure helpers behind the Health charts (#576): scales, ticks, the 7-day
 * average and how a value reads with its unit. No React, no DOM.
 */
import type { HealthChartPoint } from "../types/healthPage";

const DAY_MS = 86_400_000;

/** Midnight UTC of an ISO date, so day gaps are whole numbers. */
export function dayNumber(iso: string): number {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return Math.round(Date.UTC(y, (m ?? 1) - 1, d ?? 1) / DAY_MS);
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
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** "13 Dec" */
export function formatDay(iso: string): string {
  const [, m, d] = iso.slice(0, 10).split("-").map(Number);
  if (!m || !d) return iso;
  return `${d} ${MONTHS[m - 1]}`;
}

/** "Mon 21 Sep" */
export function formatWeekdayDay(iso: string): string {
  const weekday = WEEKDAYS[new Date(dayNumber(iso) * DAY_MS).getUTCDay()];
  return `${weekday} ${formatDay(iso)}`;
}

function trim(value: number, digits: number): string {
  return value.toFixed(digits).replace(/\.0+$/, "");
}

/** A value with its unit: "72.4 kg", "1,450 kcal", "6h 40m", "45 min". */
export function formatValue(value: number, unit: string | null): string {
  switch (unit) {
    case "kg":
      return `${value.toFixed(1)} kg`;
    case "kcal":
      return `${Math.round(value).toLocaleString("en-US")} kcal`;
    case "h": {
      const minutes = Math.round(value * 60);
      const h = Math.floor(minutes / 60);
      const m = minutes % 60;
      return m === 0 ? `${h}h` : `${h}h ${String(m).padStart(2, "0")}m`;
    }
    case "min":
      return `${Math.round(value)} min`;
    case "episodes":
      return `${Math.round(value)} ${Math.round(value) === 1 ? "episode" : "episodes"}`;
    case "days":
      return `${Math.round(value)} days`;
    case null:
      return trim(value, 1);
    default:
      return `${trim(value, 1)} ${unit}`;
  }
}

/** Axis label for a tick: the number only for kcal/kg, hours as "6h". */
export function formatTick(value: number, unit: string | null): string {
  if (unit === "h") return `${trim(value, 1)}h`;
  if (unit === "kcal") return Math.round(value).toLocaleString("en-US");
  // A half step (81.5) keeps its decimal at any size; rounding it to "82"
  // printed the same label twice on a narrow weight range.
  return trim(value, Number.isInteger(value) ? 0 : 1);
}

/**
 * Trailing 7-day average, by calendar day: the mean of the readings in the 7
 * days ending on each point. A point with no reading in that window is null.
 */
export function movingAverage7(
  points: ReadonlyArray<Pick<HealthChartPoint, "x" | "y">>,
): (number | null)[] {
  const days = points.map((p) => dayNumber(p.x));
  return points.map((_, i) => {
    let sum = 0;
    let count = 0;
    for (let j = i; j >= 0 && days[i] - days[j] < 7; j--) {
      const y = points[j].y;
      if (y !== null) {
        sum += y;
        count += 1;
      }
    }
    return count === 0 ? null : sum / count;
  });
}

/** Up to `count` round ticks covering [lo, hi]. */
export function niceTicks(
  lo: number,
  hi: number,
  count = 3,
): { ticks: number[]; lo: number; hi: number } {
  if (hi <= lo) hi = lo + 1;
  const rough = (hi - lo) / Math.max(count - 1, 1);
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const step =
    [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= rough) ??
    10 * magnitude;
  const start = Math.floor(lo / step) * step;
  const end = Math.ceil(hi / step) * step;
  const ticks: number[] = [];
  for (let t = start; t <= end + step / 2; t += step) {
    ticks.push(Math.round(t * 1e6) / 1e6);
  }
  return { ticks, lo: start, hi: end };
}

export interface Extreme {
  index: number;
  y: number;
  x: string;
}

/** The lowest, highest and latest reading among points that have one. */
export function chartStats(
  points: ReadonlyArray<Pick<HealthChartPoint, "x" | "y">>,
): { low: Extreme; high: Extreme; latest: Extreme } | null {
  let low: Extreme | null = null;
  let high: Extreme | null = null;
  let latest: Extreme | null = null;
  points.forEach((p, index) => {
    if (p.y === null) return;
    const here = { index, y: p.y, x: p.x };
    if (low === null || p.y < low.y) low = here;
    if (high === null || p.y > high.y) high = here;
    latest = here;
  });
  return low && high && latest ? { low, high, latest } : null;
}
