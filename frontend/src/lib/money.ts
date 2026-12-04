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

/** A whole count, Indian-grouped: `129561` → `1,29,561`. */
export function formatCount(count: number): string {
  const whole = Math.max(0, Math.round(count));
  return groupIndian(String(whole));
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
/**
 * The owner-local day of a stored instant ("2026-12-03T18:29:59" is naive UTC):
 * when an account's balance was stated. `null` when it never was.
 */
export function balanceDay(asOf: string | null): string | null {
  if (!asOf) return null;
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(asOf);
  const instant = new Date(hasZone ? asOf : `${asOf}Z`);
  if (Number.isNaN(instant.getTime())) return null;
  const month = String(instant.getMonth() + 1).padStart(2, "0");
  const day = String(instant.getDate()).padStart(2, "0");
  return `${instant.getFullYear()}-${month}-${day}`;
}

export function formatShortDate(iso: string | null): string {
  if (!iso) return "—";
  const [, month, day] = iso.split("-").map(Number);
  const name = MONTHS[(month ?? 1) - 1] ?? "";
  return `${day} ${name}`;
}

/** "2026-11-11", "2026-11-15" → "11–15 Nov"; across months "30 Nov – 2 Dec". */
export function formatDateSpan(first: string, last: string): string {
  if (first === last) return formatShortDate(first);
  const [, firstMonth, firstDay] = first.split("-").map(Number);
  const [, lastMonth] = last.split("-").map(Number);
  if (first.slice(0, 7) === last.slice(0, 7) || firstMonth === lastMonth) {
    return `${firstDay}–${formatShortDate(last)}`;
  }
  return `${formatShortDate(first)} – ${formatShortDate(last)}`;
}

/**
 * A trip tag reads as a trip: `vizag-trip` (or `vizag-trip-nov-2026`) →
 * "Vizag trip · 11–15 Nov"; null for any other tag (#361).
 */
export function formatTripLabel(
  tag: string,
  first: string,
  last: string,
): string | null {
  const match = /^(.+)-trip(?:-[a-z]{3}-\d{4}(?:-\d+)?)?$/.exec(tag);
  if (!match) return null;
  const city = match[1]
    .split("-")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
  return `${city} trip · ${formatDateSpan(first, last)}`;
}

/** "2026-10-31" → "31 Oct 2026" (a statement date); tolerant of a null date. */
export function formatStatementDate(iso: string | null): string {
  return iso ? `${formatShortDate(iso)} ${iso.slice(0, 4)}` : "—";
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

/** "Until payday 29 Dec" — the window the first Available answer covers. */
export function untilPaydayLabel(window: FinanceWindow): string {
  return `Until payday ${formatShortDate(window.end)}`;
}

// --- Month and feed helpers (#350) -------------------------------------------

const LONG_MONTHS = [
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
];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** "2026-11-16" → "2026-11". */
export function monthOf(iso: string): string {
  return iso.slice(0, 7);
}

/** Step a `YYYY-MM` month by `delta` months ("2026-01", -1 → "2025-12"). */
export function shiftMonth(month: string, delta: number): string {
  const [year, monthNumber] = month.split("-").map(Number);
  const index = year * 12 + (monthNumber - 1) + delta;
  const nextYear = Math.floor(index / 12);
  const nextMonth = (index % 12) + 1;
  return `${nextYear}-${String(nextMonth).padStart(2, "0")}`;
}

/** "2026-11" → "November 2026". */
export function formatMonthLong(month: string): string {
  const [year, monthNumber] = month.split("-").map(Number);
  return `${LONG_MONTHS[(monthNumber ?? 1) - 1] ?? month} ${year}`;
}

/** The feed's day heading: "Today", "Yesterday", else "Sat, 14 Nov". */
export function formatFeedDay(iso: string, today: string): string {
  if (iso === today) return "Today";
  const day = new Date(`${iso}T12:00:00`);
  const yesterday = new Date(`${today}T12:00:00`);
  yesterday.setDate(yesterday.getDate() - 1);
  if (day.toDateString() === yesterday.toDateString()) return "Yesterday";
  return `${WEEKDAYS[day.getDay()]}, ${formatShortDate(iso)}`;
}

/** What a row is called: the AI title, else the merchant, else "Unnamed". */
export function transactionTitle(transaction: {
  title?: string | null;
  merchant?: string | null;
}): string {
  return transaction.title?.trim() || transaction.merchant?.trim() || "Unnamed";
}

/** A tag as the ledger stores it: lower-kebab, at most 40 characters. */
export function normaliseTag(raw: string): string {
  return raw
    .trim()
    .replace(/^#/, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40)
    .replace(/-+$/, "");
}

/** Split a typed tag list ("car, Vizag trip") into normalised, unique tags. */
export function parseTagInput(value: string): string[] {
  const tags = value
    .split(/[,\n]/)
    .map(normaliseTag)
    .filter((tag) => tag.length > 0);
  return Array.from(new Set(tags)).slice(0, 8);
}
