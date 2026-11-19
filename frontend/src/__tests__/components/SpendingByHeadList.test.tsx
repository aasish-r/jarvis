import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SpendingByHeadList } from "../../components/charts/SpendingByHeadList";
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

function rowNames(list: HTMLElement): string[] {
  return Array.from(list.querySelectorAll("li")).map((row) => {
    const name = row.querySelector("span");
    return name?.textContent ?? "";
  });
}

describe("SpendingByHeadList", () => {
  it("lists Heads descending with the Not sorted yet row last in its place", () => {
    render(<SpendingByHeadList heads={HEADS} mode="all" />);

    const list = screen.getByTestId("finance-by-head");
    expect(rowNames(list)).toEqual([
      "Rent",
      "Dining",
      "Not sorted yet",
      "Car service",
    ]);
    expect(within(list).getByText("₹22,000")).toBeInTheDocument();
    expect(within(list).getByText("₹31,299 total")).toBeInTheDocument();
    expect(screen.getByTestId("finance-head-unsorted")).toBeInTheDocument();
  });

  it("re-renders the list in Everyday and One-off", () => {
    const { rerender } = render(
      <SpendingByHeadList heads={HEADS} mode="everyday" />,
    );
    let list = screen.getByTestId("finance-by-head");
    expect(rowNames(list)).toEqual(["Rent", "Dining", "Not sorted yet"]);
    expect(within(list).getByText("₹28,299 total")).toBeInTheDocument();

    rerender(<SpendingByHeadList heads={HEADS} mode="oneoff" />);
    list = screen.getByTestId("finance-by-head");
    expect(rowNames(list)).toEqual(["Car service", "Not sorted yet"]);
    expect(within(list).getByText("₹3,000 total")).toBeInTheDocument();
    expect(within(list).getByText("₹2,000")).toBeInTheDocument();
    expect(within(list).getByText("₹1,000")).toBeInTheDocument();
  });

  it("says quietly when a mode has nothing to show", () => {
    render(<SpendingByHeadList heads={[HEADS[0], HEADS[3]]} mode="oneoff" />);

    expect(
      screen.getByText("No one-off spending this month."),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("finance-head-unsorted")).toBeNull();
  });
});
