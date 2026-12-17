import type { Day } from "./types.ts";

const MS = 864e5;
/** Days since 1970 for an ISO day, and back. UTC on purpose: a Day has no time and no zone. */
export const num = (d: Day): number => Math.round(Date.parse(`${d}T00:00Z`) / MS);
export const iso = (n: number): Day => new Date(n * MS).toISOString().slice(0, 10);
export const plus = (d: Day, n: number): Day => iso(num(d) + n);
/** 0 = Monday. */
export const weekday = (n: number): number => (new Date(n * MS).getUTCDay() + 6) % 7;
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
