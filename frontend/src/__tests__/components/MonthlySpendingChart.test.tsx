import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MonthlySpendingChart } from "../../components/charts/MonthlySpendingChart";
import type { FinanceTrendMonth } from "../../types/finance";

const MONTHS: FinanceTrendMonth[] = [
  { month: "2026-08", total_minor: 6_789_000, one_off_minor: 220_000 },
  { month: "2026-09", total_minor: 5_930_000, one_off_minor: 1_850_000 },
  { month: "2026-10", total_minor: 4_822_600, one_off_minor: 529_900 },
];

describe("MonthlySpendingChart", () => {
  it("renders every month in the range without inventing one", () => {
    render(<MonthlySpendingChart months={MONTHS} mode="all" />);

    expect(screen.getByText("Aug")).toBeInTheDocument();
    expect(screen.getByText("Sep")).toBeInTheDocument();
    expect(screen.getByText("Oct")).toBeInTheDocument();
    expect(
      screen.getByRole("img", { name: "Monthly spending, all" }),
    ).toBeInTheDocument();
  });

  it("stacks the regular baseline and the one-off part in All", () => {
    render(<MonthlySpendingChart months={MONTHS} mode="all" />);

    expect(screen.getAllByTestId("finance-month-chart-one-off")).toHaveLength(
      MONTHS.length,
    );
    // Indian grouping on the value labels: ₹67,890 / ₹59,300 / ₹48,226.
    expect(screen.getByText("₹67,890")).toBeInTheDocument();
    expect(screen.getByText("₹59,300")).toBeInTheDocument();
    expect(screen.getByText("₹48,226")).toBeInTheDocument();
    // Axis ticks read in compact rupees, not paise.
    expect(screen.getByText("₹80k")).toBeInTheDocument();
    expect(screen.getByText("Regular")).toBeInTheDocument();
    expect(screen.getByText("One-off")).toBeInTheDocument();
  });

  it("shows the regular series when Regular is active", () => {
    render(<MonthlySpendingChart months={MONTHS} mode="regular" />);

    expect(
      screen.getByRole("img", { name: "Monthly spending, regular" }),
    ).toBeInTheDocument();
    // September regular is ₹59,300 − ₹18,500.
    expect(screen.getByText("₹40,800")).toBeInTheDocument();
    expect(screen.queryByTestId("finance-month-chart-one-off")).toBeNull();
  });

  it("shows only the one-off series when One-off is active", () => {
    render(<MonthlySpendingChart months={MONTHS} mode="oneoff" />);

    expect(
      screen.getByRole("img", { name: "Monthly spending, one-off" }),
    ).toBeInTheDocument();
    expect(screen.getByText("₹18,500")).toBeInTheDocument();
    expect(screen.getByText("₹2,200")).toBeInTheDocument();
    expect(screen.queryByTestId("finance-month-chart-regular")).toBeNull();
  });

  it("renders a refund-heavy month below the baseline with its label", () => {
    render(
      <MonthlySpendingChart
        months={[
          { month: "2026-09", total_minor: 5_930_000, one_off_minor: 0 },
          { month: "2026-10", total_minor: -120_000, one_off_minor: -20_000 },
        ]}
        mode="all"
      />,
    );

    expect(screen.getByText("−₹1,200")).toBeInTheDocument();
    expect(
      screen.getByTestId("finance-month-chart-negative"),
    ).toBeInTheDocument();
    expect(screen.getByText("Net refund")).toBeInTheDocument();
  });

  it("renders nothing when the range is empty", () => {
    const { container } = render(
      <MonthlySpendingChart months={[]} mode="all" />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the month and amount in a tooltip on hover, with the one-off part in All", () => {
    render(<MonthlySpendingChart months={MONTHS} mode="all" />);
    expect(screen.queryByRole("tooltip")).toBeNull();

    fireEvent.mouseEnter(screen.getAllByTestId("finance-month-chart-hit")[1]);
    const tooltip = screen.getByRole("tooltip");
    expect(tooltip).toHaveTextContent("Sep");
    expect(tooltip).toHaveTextContent("₹59,300");
    expect(tooltip).toHaveTextContent("₹18,500 one-off");

    fireEvent.mouseLeave(screen.getAllByTestId("finance-month-chart-hit")[1]);
    expect(screen.queryByRole("tooltip")).toBeNull();
  });

  it("reports the tapped month only when a handler is given", () => {
    const onSelectMonth = vi.fn();
    const { rerender } = render(
      <MonthlySpendingChart months={MONTHS} mode="regular" />,
    );
    // The Pane passes none: a tap is a no-op.
    fireEvent.click(screen.getAllByTestId("finance-month-chart-hit")[0]);

    rerender(
      <MonthlySpendingChart
        months={MONTHS}
        mode="regular"
        onSelectMonth={onSelectMonth}
      />,
    );
    fireEvent.click(screen.getAllByTestId("finance-month-chart-hit")[2]);
    expect(onSelectMonth).toHaveBeenCalledExactlyOnceWith("2026-10");
  });
});
