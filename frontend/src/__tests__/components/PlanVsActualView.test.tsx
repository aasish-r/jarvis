import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PlanVsActualView } from "../../viewComponents/PlanVsActualView";

describe("PlanVsActualView", () => {
  it("shows planned and measured away minutes with the server's label", () => {
    render(
      <PlanVsActualView
        payload={{
          plan_vs_actual: {
            date: "2026-10-20",
            planned_minutes: 45,
            away_minutes: 22,
            label: "away 22 of 45",
            items: [
              {
                title: "Deep work",
                planned_minutes: 45,
                away_minutes: 22,
                status: "done",
              },
            ],
          },
        }}
      />,
    );
    expect(screen.getByTestId("coaching-plan-vs-actual")).toBeInTheDocument();
    expect(screen.getByText("away 22 of 45")).toBeInTheDocument();
    expect(screen.getByText("22 of 45 min")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Away minutes are measured from your calendar, not from what you did.",
      ),
    ).toBeInTheDocument();
  });

  it("never claims attention or focus", () => {
    const { container } = render(
      <PlanVsActualView
        payload={{
          plan_vs_actual: {
            date: "2026-10-20",
            planned_minutes: 0,
            away_minutes: 0,
            label: "away 0 of 0",
            items: [],
          },
        }}
      />,
    );
    expect(container.textContent?.toLowerCase()).not.toContain("focused");
    expect(container.textContent?.toLowerCase()).not.toContain("attention");
    expect(
      screen.getByText("Nothing was planned for this day."),
    ).toBeInTheDocument();
  });

  it("renders nothing without a payload", () => {
    const { container } = render(<PlanVsActualView payload={{}} />);
    expect(container).toBeEmptyDOMElement();
  });
});
