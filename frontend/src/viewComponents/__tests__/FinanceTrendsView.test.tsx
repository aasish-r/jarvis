import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  FinanceTrendsView,
  type FinanceTrendsPayload,
} from "../FinanceTrendsView";
import { getViewComponent } from "../../viewComponents";

const PAYLOAD: FinanceTrendsPayload = {
  total: [
    { month: "2026-09", total_minor: 5_930_000, one_off_minor: 1_850_000 },
    { month: "2026-10", total_minor: 4_822_600, one_off_minor: 529_900 },
  ],
  by_head: [
    {
      head_id: "h-rent",
      name: "Rent",
      total_minor: 2_200_000,
      one_off_minor: 0,
    },
    {
      head_id: null,
      name: "Not sorted yet",
      total_minor: 308_900,
      one_off_minor: 100_000,
    },
  ],
  current_month_total_minor: 4_822_600,
  current_month_one_off_minor: 529_900,
};

describe("FinanceTrendsView", () => {
  it("renders the backend payload with the same renderer as the page", () => {
    render(<FinanceTrendsView payload={PAYLOAD} />);

    const view = screen.getByTestId("finance-trends-view");
    expect(view).toBeInTheDocument();
    expect(screen.getByTestId("finance-trends-card")).toBeInTheDocument();
    // The current-month hero in All mode.
    expect(within(view).getAllByText("₹48,226").length).toBeGreaterThan(0);
    expect(screen.getByText("Not sorted yet")).toBeInTheDocument();
    expect(
      screen.getByRole("img", { name: /monthly spending/i }),
    ).toBeInTheDocument();
  });

  it("filters the Pane chart and by-Head list together", () => {
    render(<FinanceTrendsView payload={PAYLOAD} />);

    const view = screen.getByTestId("finance-trends-view");
    fireEvent.click(within(view).getByRole("button", { name: "One-off" }));

    const byHead = screen.getByTestId("finance-by-head");
    expect(within(byHead).getByText("₹1,000 total")).toBeInTheDocument();
    expect(
      within(screen.getByTestId("finance-head-unsorted")).getByText("₹1,000"),
    ).toBeInTheDocument();
    expect(within(byHead).queryByText("Rent")).toBeNull();

    fireEvent.click(within(view).getByRole("button", { name: "Regular" }));
    expect(
      within(screen.getByTestId("finance-by-head")).getByText("Rent"),
    ).toBeInTheDocument();
  });

  it("normalises a payload persisted before the by-Head split", () => {
    render(
      <FinanceTrendsView
        payload={{
          total: [
            {
              month: "2026-10",
              total_minor: 4_822_600,
              one_off_minor: 529_900,
            },
          ],
          by_head: [
            { head_id: null, name: "Not sorted yet", total_minor: 308_900 },
          ],
          current_month_total_minor: 4_822_600,
          current_month_one_off_minor: 529_900,
        }}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Regular" }));
    expect(
      within(screen.getByTestId("finance-by-head")).getByText("₹3,089"),
    ).toBeInTheDocument();
  });

  it("degrades quietly when the payload is not ready", () => {
    render(<FinanceTrendsView payload={{}} />);
    expect(
      screen.getByText("Spending trends aren't ready yet."),
    ).toBeInTheDocument();
  });

  it("renders a refunded one-off month honestly", () => {
    render(
      <FinanceTrendsView
        payload={{
          total: [
            {
              month: "2026-09",
              total_minor: 5_930_000,
              one_off_minor: 1_850_000,
            },
            {
              month: "2026-10",
              total_minor: 4_822_600,
              one_off_minor: -50_000,
            },
          ],
          by_head: [
            {
              head_id: null,
              name: "Not sorted yet",
              total_minor: 4_822_600,
              one_off_minor: -50_000,
            },
          ],
          current_month_total_minor: 4_822_600,
          current_month_one_off_minor: -50_000,
        }}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "One-off" }));

    const byHead = screen.getByTestId("finance-by-head");
    expect(within(byHead).getByText("−₹500 total")).toBeInTheDocument();
    expect(within(byHead).getByText("−₹500")).toBeInTheDocument();
    // The hero shows the net refund, not a clamped zero.
    expect(screen.getAllByText("−₹500").length).toBeGreaterThan(0);
  });

  it("is registered with the backend spec's title and pane form", () => {
    const registration = getViewComponent("finance.trends");
    expect(registration).toMatchObject({
      id: "finance.trends",
      title: "Spending trends",
      form: "pane",
    });
    expect(registration?.component).toBe(FinanceTrendsView);
  });
});
