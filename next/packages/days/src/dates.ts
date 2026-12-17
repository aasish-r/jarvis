import type { Day } from "./types.ts";

const MS = 864e5;
/** Days since 1970 for an ISO day, and back. UTC on purpose: a Day has no time and no zone. */
// Remembered both ways, because the rules convert the same few hundred days thousands of times a drag.
const nums = new Map<Day, number>();
const isos = new Map<number, Day>();
export const num = (d: Day): number => {
  let n = nums.get(d);
  if (n === undefined) {
    if (nums.size > 50_000) nums.clear();
    n = Math.round(Date.parse(`${d}T00:00Z`) / MS);
    nums.set(d, n);
  }
  return n;
};
export const iso = (n: number): Day => {
  let d = isos.get(n);
  if (d === undefined) {
    if (isos.size > 50_000) isos.clear();
    d = new Date(n * MS).toISOString().slice(0, 10);
    isos.set(n, d);
  }
  return d;
};
export const plus = (d: Day, n: number): Day => iso(num(d) + n);
/** 0 = Monday. Day 0 (1 January 1970) was a Thursday. */
export const weekday = (n: number): number => (((n + 3) % 7) + 7) % 7;
export const monday = (n: number): number => n - weekday(n);
export const dayOfMonth = (n: number): number => new Date(n * MS).getUTCDate();
export const lastOfMonth = (n: number): number => {
  const d = new Date(n * MS);
  return new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate();
};
export const MONTHS = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
] as const;
export const monthOf = (n: number): string => MONTHS[new Date(n * MS).getUTCMonth()] ?? "";
/** The local calendar day of a moment. The only place a clock meets a Day. */
export const today = (now: Date = new Date()): Day =>
  `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
/** Monday first, to match `weekday`. */
export const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"] as const;
