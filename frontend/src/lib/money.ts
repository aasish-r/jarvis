/** Money formatting and input parsing (#327). Framework-free and unit-tested. */

import type { FinanceWindow } from "../types/finance";

const MINOR_PER_RUPEE = 100;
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

/** Group a digit string the Indian way: last three, then pairs (1,29,561). */
function groupIndian(digits: string): string {
  if (digits.length <= 3) return digits;
  const head = digits.slice(0, -3);
  const tail = digits.slice(-3);
  const parts: string[] = [];
  let rest = head;
  while (rest.length > 2) {
    parts.unshift(rest.slice(-2));
    rest = rest.slice(0, -2);
  }
  if (rest) parts.unshift(rest);
  return [...parts, tail].join(",");
}

/** `12956100` → `₹1,29,561`; paise are shown only when present. */
export function formatInr(minor: number): string {
  const rounded = Math.round(minor);
  const sign = rounded < 0 ? "−" : "";
  const absolute = Math.abs(rounded);
  const rupees = Math.floor(absolute / MINOR_PER_RUPEE);
  const paise = absolute % MINOR_PER_RUPEE;
  const base = `${sign}₹${groupIndian(String(rupees))}`;
  return paise ? `${base}.${String(paise).padStart(2, "0")}` : base;
}

/** `+ ₹1,84,500` / `− ₹18,400` for an Available component row. */
export function formatSignedInr(minor: number, sign: "+" | "−"): string {
  return `${sign} ${formatInr(Math.abs(minor))}`;
}

/**
 * Parse a rupee input ("2400", "2,400", "₹2400.50") to paise, or null when it
 * is not a valid non-negative amount with at most two decimals.
 */
export function parseRupeeInput(value: string): number | null {
  const cleaned = value.replace(/[₹,\s]/g, "");
  if (!/^\d+(?:\.\d{1,2})?$/.test(cleaned)) return null;
  return Math.round(Number(cleaned) * MINOR_PER_RUPEE);
}

/** Paise to an editable rupee string ("2000" / "2000.50"). */
export function minorToRupeeInput(minor: number): string {
  const rupees = Math.floor(minor / MINOR_PER_RUPEE);
  const paise = minor % MINOR_PER_RUPEE;
  return paise ? `${rupees}.${String(paise).padStart(2, "0")}` : `${rupees}`;
}

/** "2026-11-29" → "29 Nov"; tolerant of a null date. */
export function formatShortDate(iso: string | null): string {
  if (!iso) return "—";
  const [, month, day] = iso.split("-").map(Number);
  const name = MONTHS[(month ?? 1) - 1] ?? "";
  return `${day} ${name}`;
}

/** "2026-10" → "Oct"; a January bucket carries its year (e.g. "Jan 27"). */
export function formatMonthLabel(month: string): string {
  const [year, monthNumber] = month.split("-").map(Number);
  const name = MONTHS[(monthNumber ?? 1) - 1] ?? month;
  return monthNumber === 1 ? `${name} ${String(year).slice(-2)}` : name;
}

/** "until 29 Nov" — the window the Available number is computed for. */
export function windowLabel(window: FinanceWindow): string {
  return `until ${formatShortDate(window.end)}`;
}

export function isNegative(minor: number): boolean {
  return minor < 0;
}
