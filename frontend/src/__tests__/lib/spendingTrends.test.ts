import { describe, expect, it } from "vitest";
import {
  byHeadRows,
  compactInr,
  currentMonthSpend,
  emptyHeadText,
  hasSpending,
  monthSpend,
  TREND_MODE_LABELS,
  TREND_MODES,
} from "../../components/charts/spendingTrends";
import type { FinanceTrendHead } from "../../types/finance";

const HEADS: FinanceTrendHead[] = [
  { head_id: "h-rent", name: "Rent", total_minor: 2_200_000, one_off_minor: 0 },
  {
    head_id: "h-car",
    name: "Car service",
    total_minor: 200_000,
    one_off_minor: 200_000,
  },
  {
    head_id: null,
    name: "Not sorted yet",
    total_minor: 308_900,
    one_off_minor: 100_000,
  },
  {
    head_id: "h-dining",
    name: "Dining",
    total_minor: 421_000,
    one_off_minor: 0,
  },
];

describe("spending trend shaping", () => {
  it("splits a month into everyday and one-off with simple arithmetic", () => {
    const month = { total_minor: 4_822_600, one_off_minor: 529_900 };

    expect(monthSpend(month, "all")).toBe(4_822_600);
    expect(monthSpend(month, "everyday")).toBe(4_292_700);
    expect(monthSpend(month, "oneoff")).toBe(529_900);
  });

  it("computes the current-month number the same way", () => {
    expect(currentMonthSpend(4_822_600, 529_900, 0, "all")).toBe(4_822_600);
    expect(currentMonthSpend(4_822_600, 529_900, 0, "everyday")).toBe(
      4_292_700,
    );
    expect(currentMonthSpend(4_822_600, 529_900, 0, "oneoff")).toBe(529_900);
  });

  it("orders by-Head rows descending and keeps Not sorted yet", () => {
    const rows = byHeadRows(HEADS, "all");

    expect(rows.map((row) => row.name)).toEqual([
      "Rent",
      "Dining",
      "Not sorted yet",
      "Car service",
    ]);
    expect(rows.find((row) => row.head_id === null)?.value_minor).toBe(308_900);
  });

  it("applies the one-off filter to the by-Head rows", () => {
    expect(byHeadRows(HEADS, "everyday").map((row) => row.name)).toEqual([
      "Rent",
      "Dining",
      "Not sorted yet",
    ]);
    expect(byHeadRows(HEADS, "oneoff").map((row) => row.name)).toEqual([
      "Car service",
      "Not sorted yet",
    ]);
    expect(byHeadRows(HEADS, "oneoff")[1].value_minor).toBe(100_000);
  });

  it("treats a legacy by-Head row without the split as everyday", () => {
    const rows = byHeadRows(
      [{ head_id: null, name: "Not sorted yet", total_minor: 308_900 }],
      "everyday",
    );
    expect(rows[0].value_minor).toBe(308_900);
    expect(byHeadRows([HEADS[2]], "oneoff")[0].value_minor).toBe(100_000);
  });

  it("tells an empty month apart from a spend", () => {
    expect(
      hasSpending({
        total: [{ total_minor: 0 }],
        by_head: [],
      }),
    ).toBe(false);
    expect(
      hasSpending({
        total: [{ total_minor: 0 }],
        by_head: HEADS,
      }),
    ).toBe(true);
  });

  it("formats compact axis amounts the Indian way", () => {
    expect(compactInr(0)).toBe("₹0");
    expect(compactInr(2_000_000)).toBe("₹20k");
    expect(compactInr(12_000_000)).toBe("₹1.2L");
    expect(compactInr(-2_000_000)).toBe("−₹20k");
  });

  it("keeps the by-Head empty copy mode-specific", () => {
    expect(emptyHeadText("all")).toBe("Nothing sorted this month.");
    expect(emptyHeadText("everyday")).toBe("No everyday spending this month.");
    expect(emptyHeadText("oneoff")).toBe("No one-off spending this month.");
  });
});

describe("recurring split (#517)", () => {
  const month = {
    total_minor: 100_000,
    one_off_minor: 10_000,
    recurring_minor: 30_000,
  };

  it("makes recurring + everyday + one-off the total", () => {
    expect(monthSpend(month, "recurring")).toBe(30_000);
    expect(monthSpend(month, "everyday")).toBe(60_000);
    expect(monthSpend(month, "oneoff")).toBe(10_000);
    expect(
      monthSpend(month, "recurring") +
        monthSpend(month, "everyday") +
        monthSpend(month, "oneoff"),
    ).toBe(monthSpend(month, "all"));
  });

  it("reads the current month and by-Head rows the same way", () => {
    expect(currentMonthSpend(100_000, 10_000, 30_000, "recurring")).toBe(
      30_000,
    );
    const rows = byHeadRows(
      [
        {
          head_id: "h",
          name: "Fun",
          total_minor: 69_900,
          one_off_minor: 0,
          recurring_minor: 49_900,
        },
      ],
      "recurring",
    );
    expect(rows).toEqual([{ head_id: "h", name: "Fun", value_minor: 49_900 }]);
  });

  it("offers All, Everyday, Recurring, One-off in that order", () => {
    expect(TREND_MODES.map((mode) => TREND_MODE_LABELS[mode])).toEqual([
      "All",
      "Everyday",
      "Recurring",
      "One-off",
    ]);
  });
});
