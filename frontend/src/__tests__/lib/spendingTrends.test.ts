import { describe, expect, it } from "vitest";
import {
  byHeadRows,
  compactInr,
  currentMonthSpend,
  emptyHeadText,
  hasSpending,
  monthSpend,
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
  it("splits a month into regular and one-off with simple arithmetic", () => {
    const month = { total_minor: 4_822_600, one_off_minor: 529_900 };

    expect(monthSpend(month, "all")).toBe(4_822_600);
    expect(monthSpend(month, "regular")).toBe(4_292_700);
    expect(monthSpend(month, "oneoff")).toBe(529_900);
  });

  it("computes the current-month number the same way", () => {
    expect(currentMonthSpend(4_822_600, 529_900, "all")).toBe(4_822_600);
    expect(currentMonthSpend(4_822_600, 529_900, "regular")).toBe(4_292_700);
    expect(currentMonthSpend(4_822_600, 529_900, "oneoff")).toBe(529_900);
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
    expect(byHeadRows(HEADS, "regular").map((row) => row.name)).toEqual([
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

  it("treats a legacy by-Head row without the split as regular", () => {
    const rows = byHeadRows(
      [{ head_id: null, name: "Not sorted yet", total_minor: 308_900 }],
      "regular",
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
    expect(emptyHeadText("regular")).toBe("No regular spending this month.");
    expect(emptyHeadText("oneoff")).toBe("No one-off spending this month.");
  });
});
