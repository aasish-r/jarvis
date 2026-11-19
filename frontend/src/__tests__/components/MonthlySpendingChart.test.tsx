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

  it("stacks Recurring, Everyday and One-off in All", () => {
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
    expect(screen.getByText("Recurring")).toBeInTheDocument();
    expect(screen.getByText("One-off")).toBeInTheDocument();
  });

  it("shows the everyday series when Everyday is active", () => {
    render(<MonthlySpendingChart months={MONTHS} mode="everyday" />);

    expect(
      screen.getByRole("img", { name: "Monthly spending, everyday" }),
    ).toBeInTheDocument();
    // September everyday is ₹59,300 − ₹18,500.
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
    expect(screen.queryByTestId("finance-month-chart-everyday")).toBeNull();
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
      <MonthlySpendingChart months={MONTHS} mode="everyday" />,
    );
    // The Pane passes none: a tap is a no-op.
    fireEvent.click(screen.getAllByTestId("finance-month-chart-hit")[0]);

    rerender(
      <MonthlySpendingChart
        months={MONTHS}
        mode="everyday"
        onSelectMonth={onSelectMonth}
      />,
    );
    fireEvent.click(screen.getAllByTestId("finance-month-chart-hit")[2]);
    expect(onSelectMonth).toHaveBeenCalledExactlyOnceWith("2026-10");
  });
});

describe("MonthlySpendingChart split (#517)", () => {
  const SPLIT: FinanceTrendMonth[] = [
    {
      month: "2026-09",
      total_minor: 100_000,
      one_off_minor: 10_000,
      recurring_minor: 30_000,
      probably_spending_minor: 20_000,
      probably_spending_count: 2,
    },
    { month: "2026-10", total_minor: 50_000, one_off_minor: 0 },
  ];

  it("stacks Recurring, Everyday and One-off with a labelled ghost on top", () => {
    render(<MonthlySpendingChart months={SPLIT} mode="all" />);

    expect(screen.getAllByTestId("finance-month-chart-recurring")).toHaveLength(
      2,
    );
    expect(screen.getAllByTestId("finance-month-chart-everyday")).toHaveLength(
      2,
    );
    // Only the month with an estimate gets a ghost, and the legend names it.
    expect(screen.getAllByTestId("finance-month-chart-probably")).toHaveLength(
      1,
    );
    expect(screen.getByText("probably")).toBeInTheDocument();
    // The value label stays the proven total, never total + ghost.
    expect(screen.getByText("₹1,000")).toBeInTheDocument();
    expect(screen.queryByText("₹1,200")).toBeNull();
  });

  it("draws the ghost above the stack, in warm tokens only", () => {
    render(<MonthlySpendingChart months={SPLIT} mode="all" />);

    const ghost = screen.getByTestId("finance-month-chart-probably");
    const oneOff = screen.getAllByTestId("finance-month-chart-one-off")[0];
    expect(Number(ghost.getAttribute("y"))).toBeLessThan(
      Number(oneOff.getAttribute("y")),
    );
    expect(ghost).toHaveClass("fill-accent-gold-pale");
  });

  it("isolates Recurring, with no ghost or other segments", () => {
    render(<MonthlySpendingChart months={SPLIT} mode="recurring" />);

    expect(
      screen.getByRole("img", { name: "Monthly spending, recurring" }),
    ).toBeInTheDocument();
    expect(screen.getAllByText("₹300").length).toBeGreaterThan(0);
    expect(screen.queryByTestId("finance-month-chart-probably")).toBeNull();
    expect(screen.queryByTestId("finance-month-chart-one-off")).toBeNull();
  });

  it("treats a payload without the split as all Everyday", () => {
    render(<MonthlySpendingChart months={[SPLIT[1]]} mode="everyday" />);
    expect(screen.getAllByText("₹500").length).toBeGreaterThan(0);
  });

  it("names the split and the estimate in the tooltip", () => {
    render(<MonthlySpendingChart months={SPLIT} mode="all" />);
    fireEvent.mouseEnter(screen.getAllByTestId("finance-month-chart-hit")[0]);
    const tooltip = screen.getByRole("tooltip");
    expect(tooltip).toHaveTextContent("₹300 recurring");
    expect(tooltip).toHaveTextContent("₹600 everyday");
    expect(tooltip).toHaveTextContent("₹100 one-off");
    expect(tooltip).toHaveTextContent("probably ₹200 more");
  });
});
