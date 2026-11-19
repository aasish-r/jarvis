import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SpendingTrendsCard } from "../../components/finance/SpendingTrendsCard";
import type { FinanceTrends } from "../../types/finance";

const TRENDS: FinanceTrends = {
  total: [
    { month: "2026-09", total_minor: 5_930_000, one_off_minor: 1_850_000 },
    { month: "2026-10", total_minor: 4_822_600, one_off_minor: 529_900 },
  ],
  by_head: [{ head_id: "h", name: "Fuel", total_minor: 100, one_off_minor: 0 }],
  current_month_total_minor: 4_822_600,
  current_month_one_off_minor: 529_900,
};

describe("SpendingTrendsCard", () => {
  it("is the Pane card when no page props are given", () => {
    render(<SpendingTrendsCard trends={TRENDS} />);
    expect(screen.getByText("this month, my share")).toBeInTheDocument();
    expect(screen.getByText("Fuel")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "12M" })).toBeNull();
  });

  it("reads the selected month in the headline", () => {
    render(<SpendingTrendsCard trends={TRENDS} selectedMonth="2026-09" />);
    expect(screen.getByText("September 2026, my share")).toBeInTheDocument();
    expect(screen.getAllByText("₹59,300").length).toBeGreaterThan(0);
  });

  it("falls back to this month when the selected month is outside the window", () => {
    render(<SpendingTrendsCard trends={TRENDS} selectedMonth="2025-01" />);
    expect(screen.getByText("this month, my share")).toBeInTheDocument();
    expect(screen.queryByText("January 2025, my share")).toBeNull();
  });

  it("offers the 6/12 switch only with a handler, and can hide the Heads", () => {
    const onMonthsChange = vi.fn();
    render(
      <SpendingTrendsCard
        trends={TRENDS}
        months={6}
        onMonthsChange={onMonthsChange}
        showHeads={false}
      />,
    );
    expect(screen.getByRole("button", { name: "6M" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    fireEvent.click(screen.getByRole("button", { name: "12M" }));
    expect(onMonthsChange).toHaveBeenCalledWith(12);
    expect(screen.queryByText("Fuel")).toBeNull();
  });
});
