/** Spending-trends shaping shared by the Money page and the `finance.trends` Pane.
 *
 * Framework-free: the chart components own the drawing, the Money card and the
 * Assistant Pane own the filter state. Every surface reads one response, so the
 * monthly series and the by-Head list can never disagree (#328).
 */

import type { FinanceTrendHead, FinanceTrendMonth } from "../../types/finance";

export type TrendMode = "all" | "everyday" | "recurring" | "oneoff";

export const TREND_MODES: readonly TrendMode[] = [
  "all",
  "everyday",
  "recurring",
  "oneoff",
];

export const TREND_MODE_LABELS: Record<TrendMode, string> = {
  all: "All",
  everyday: "Everyday",
  recurring: "Recurring",
  oneoff: "One-off",
};

/** The parts of a month (or Head) the filters read; the split is optional so a
 * payload persisted before Recurring existed still renders (all Everyday). */
export interface SpendParts {
  total_minor: number;
  one_off_minor: number;
  recurring_minor?: number;
}

/** What is left of the total once One-off and Recurring are taken out. */
export function everydaySpend(parts: SpendParts): number {
  return parts.total_minor - parts.one_off_minor - (parts.recurring_minor ?? 0);
}

/** One by-Head row after the active filter has been applied. */
export interface SpendingHeadRow {
  head_id: string | null;
  name: string;
  value_minor: number;
}

/** The value of one month for the active filter. */
export function monthSpend(month: SpendParts, mode: TrendMode): number {
  switch (mode) {
    case "everyday":
      return everydaySpend(month);
    case "recurring":
      return month.recurring_minor ?? 0;
    case "oneoff":
      return month.one_off_minor;
    default:
      return month.total_minor;
  }
}

/** The current month's total for the active filter (from the response totals). */
export function currentMonthSpend(
  totalMinor: number,
  oneOffMinor: number,
  recurringMinor: number,
  mode: TrendMode,
): number {
  return monthSpend(
    {
      total_minor: totalMinor,
      one_off_minor: oneOffMinor,
      recurring_minor: recurringMinor,
    },
    mode,
  );
}

/**
 * The by-Head rows for the active filter: value computed the same way as the
 * monthly series, zero rows dropped, descending by value, then by name.
 */
export function byHeadRows(
  heads: readonly FinanceTrendHead[],
  mode: TrendMode,
): SpendingHeadRow[] {
  return heads
    .map((head) => ({
      head_id: head.head_id ?? null,
      name: head.name,
      value_minor: monthSpend(
        {
          total_minor: head.total_minor,
          one_off_minor: head.one_off_minor ?? 0,
          recurring_minor: head.recurring_minor ?? 0,
        },
        mode,
      ),
    }))
    .filter((row) => row.value_minor !== 0)
    .sort(
      (a, b) => b.value_minor - a.value_minor || a.name.localeCompare(b.name),
    );
}

/** True when there is anything to draw at all (an honest empty state otherwise). */
export function hasSpending(trends: {
  total: readonly Pick<FinanceTrendMonth, "total_minor">[];
  by_head: readonly FinanceTrendHead[];
}): boolean {
  return (
    trends.by_head.length > 0 ||
    trends.total.some((month) => month.total_minor !== 0)
  );
}

/** Quiet empty copy for the by-Head list in each filter mode. */
export function emptyHeadText(mode: TrendMode): string {
  switch (mode) {
    case "everyday":
      return "No everyday spending this month.";
    case "recurring":
      return "No recurring spending this month.";
    case "oneoff":
      return "No one-off spending this month.";
    default:
      return "Nothing sorted this month.";
  }
}

/** A compact axis label for a paise amount: ₹0, ₹20k, ₹1.2L. */
export function compactInr(minor: number): string {
  const rupees = Math.round(minor / 100);
  const sign = rupees < 0 ? "−" : "";
  const absolute = Math.abs(rupees);
  if (absolute >= 100_000) {
    const lakhs = absolute / 100_000;
    return `${sign}₹${Number.isInteger(lakhs) ? lakhs : lakhs.toFixed(1)}L`;
  }
  if (absolute >= 1_000) {
    const thousands = absolute / 1_000;
    return `${sign}₹${Number.isInteger(thousands) ? thousands : Math.round(thousands)}k`;
  }
  return `${sign}₹${absolute}`;
}

/** Total of the visible by-Head rows, in the same mode as the list. */
export function headRowsTotal(rows: readonly SpendingHeadRow[]): number {
  return rows.reduce((sum, row) => sum + row.value_minor, 0);
}
