import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { HealthCycleRail } from "../../components/HealthCycleRail";

describe("HealthCycleRail", () => {
  it("aligns spans and every nonoverlapping concern to the selected date range", () => {
    render(
      <HealthCycleRail
        dateFrom="2026-09-01"
        dateTo="2026-09-10"
        isError={false}
        rail={{
          recorded: [{ start_date: "2026-09-03", end_date: "2026-09-05" }],
          estimate: {
            start_date: "2026-09-07",
            end_date: "2026-09-09",
            late_days: 0,
          },
        }}
        items={[
          {
            item_type: "occurrence",
            occurrence_id: "before",
            issue_id: "before",
            issue_name: "Before",
            domain: "physical",
            start_date: "2026-09-01",
            end_date: null,
            severity: null,
            context: null,
            issue_status: "open",
          },
          {
            item_type: "occurrence",
            occurrence_id: "overlap",
            issue_id: "overlap",
            issue_name: "Overlap",
            domain: "physical",
            start_date: "2026-09-04",
            end_date: null,
            severity: null,
            context: null,
            issue_status: "open",
          },
          {
            item_type: "occurrence",
            occurrence_id: "after",
            issue_id: "after",
            issue_name: "After",
            domain: "mental",
            start_date: "2026-09-10",
            end_date: null,
            severity: null,
            context: null,
            issue_status: "open",
          },
        ]}
      />,
    );

    expect(screen.getByTestId("recorded-2026-09-03")).toHaveStyle({
      top: "22.2%",
      height: "22.2%",
    });
    expect(screen.getByTestId("estimate-2026-09-07")).toHaveStyle({
      top: "66.7%",
      height: "22.2%",
    });
    expect(screen.getByText("2 days before recorded period")).toBeVisible();
    expect(screen.getByText("1 day after estimated period")).toBeVisible();
    expect(screen.queryByText(/overlap.*period/i)).not.toBeInTheDocument();
  });

  it("uses the same date canvas below the feed on mobile and beside it on desktop", () => {
    render(
      <HealthCycleRail
        dateFrom="2026-09-01"
        dateTo="2026-09-10"
        isError={false}
        rail={{ recorded: [], estimate: null }}
        items={[]}
      />,
    );
    expect(screen.getByTestId("cycle-rail")).toHaveClass(
      "border-t",
      "lg:border-l",
      "lg:border-t-0",
    );
    expect(screen.getByTestId("cycle-rail-canvas")).toHaveClass(
      "relative",
      "min-h-[20rem]",
      "lg:min-h-full",
    );
  });
});
