import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FinanceOverviewView } from "../../viewComponents/FinanceOverviewView";
import type { FinanceOverviewPayload } from "../../viewComponents/FinanceOverviewView";

function payload(
  overrides: Partial<FinanceOverviewPayload> = {},
): FinanceOverviewPayload {
  return {
    available_minor: 9662200,
    currency: "INR",
    window: { start: "2026-11-29", end: "2026-12-29" },
    components: {
      money_on_hand_minor: 18450000,
      card_dues_minor: 4419900,
      bills_due_minor: 3000000,
      planned_task_costs_minor: 200000,
      buffer_minor: 1000000,
    },
    accounts: [],
    bills: [
      {
        id: "card:a-1:2026-12-05",
        name: "HDFC Regalia",
        amount_minor: 4419900,
        due_on: "2026-12-05",
        recurrence: "none",
        is_active: true,
        kind: "card",
        state: "running",
        closes_on: "2026-12-12",
      },
    ],
    planned_tasks: [],
    month: { month: "2026-12", total_minor: 0, one_off_minor: 0 },
    after_salary: {
      window: { start: "2026-12-29", end: "2027-01-29" },
      salary_minor: 24700000,
      salary_seen_on: "2026-11-27",
      salary_stated: false,
      bills: [],
      bills_due_minor: 0,
      available_minor: 34362200,
    },
    ...overrides,
  };
}

const props = (p: FinanceOverviewPayload) =>
  ({ payload: p }) as Parameters<typeof FinanceOverviewView>[0];

describe("FinanceOverviewView", () => {
  it("renders the same Until payday / After salary sum as the Money page", () => {
    render(<FinanceOverviewView {...props(payload())} />);
    const card = screen.getByTestId("finance-overview-card");
    expect(card).toHaveTextContent("Until payday 29 Dec");
    expect(screen.getByTestId("finance-until-payday")).toHaveTextContent(
      "₹96,622",
    );
    expect(card).toHaveTextContent("HDFC Regalia · so far · closes 12 Dec");
    expect(card).toHaveTextContent("Salary");
    expect(card).toHaveTextContent("seen 27 Nov");
    expect(screen.getByTestId("finance-after-salary")).toHaveTextContent(
      "₹3,43,622",
    );
    expect(screen.queryByText("Card dues")).not.toBeInTheDocument();
  });

  it("stops at Until payday on an older payload", () => {
    render(
      <FinanceOverviewView {...props(payload({ after_salary: undefined }))} />,
    );
    expect(screen.getByTestId("finance-until-payday")).toBeInTheDocument();
    expect(
      screen.queryByTestId("finance-after-salary"),
    ).not.toBeInTheDocument();
  });

  it("says waiting for the first payday when no salary is known", () => {
    render(
      <FinanceOverviewView
        {...props(
          payload({
            after_salary: {
              window: { start: "2026-12-29", end: "2027-01-29" },
              salary_minor: null,
              salary_seen_on: null,
              salary_stated: false,
              bills: [],
              bills_due_minor: 0,
              available_minor: null,
            },
          }),
        )}
      />,
    );
    // The Pane names After salary even before a salary is known (AC8).
    expect(
      screen.getByTestId("finance-after-salary-waiting"),
    ).toHaveTextContent("After salary");
    expect(
      screen.getByTestId("finance-after-salary-waiting"),
    ).toHaveTextContent("waiting for your first payday");
    expect(
      screen.queryByTestId("finance-after-salary"),
    ).not.toBeInTheDocument();
  });
});
