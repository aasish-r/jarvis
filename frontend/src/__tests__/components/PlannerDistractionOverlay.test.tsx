import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PlannerDistractionOverlay } from "../../components/PlannerDistractionOverlay";
import type { PlannerDigitalWellbeingSegment } from "../../types/api";

function makeSegment(
  overrides: Partial<PlannerDigitalWellbeingSegment> = {},
): PlannerDigitalWellbeingSegment {
  return {
    start: "2026-07-08T10:00:00",
    end: "2026-07-08T10:04:00",
    label: "x.com",
    opens: 2,
    active_minutes: 4,
    category: "social",
    overlaps_planned_focus: false,
    ...overrides,
  };
}

describe("PlannerDistractionOverlay", () => {
  it("renders nothing when there are no segments", () => {
    const { container } = render(<PlannerDistractionOverlay segments={[]} />);

    expect(container.firstChild).toBeNull();
  });

  it("renders short sessions as anonymous marks", () => {
    render(<PlannerDistractionOverlay segments={[makeSegment()]} />);

    expect(screen.getByTestId("planner-distraction-overlay")).toHaveClass(
      "pointer-events-none",
    );
    expect(screen.getByTestId("planner-distraction-tick")).toHaveStyle({
      height: "8px",
    });
    expect(screen.queryByTestId("planner-distraction-block")).toBeNull();
    expect(screen.getByTestId("planner-distraction-overlay")).toHaveTextContent(
      /^$/,
    );
  });

  it("renders tiny short sessions as dots", () => {
    render(
      <PlannerDistractionOverlay
        segments={[
          makeSegment({
            end: "2026-07-08T10:01:00",
            active_minutes: 1,
          }),
        ]}
      />,
    );

    expect(screen.getByTestId("planner-distraction-dot")).toHaveStyle({
      width: "6px",
      height: "6px",
    });
  });

  it("renders long sessions as anonymous blocks with the existing minimum height", () => {
    render(
      <PlannerDistractionOverlay
        segments={[
          makeSegment({
            end: "2026-07-08T10:10:00",
            active_minutes: 10,
          }),
        ]}
      />,
    );

    expect(screen.getByTestId("planner-distraction-block")).toHaveStyle({
      height: "24px",
    });
    expect(screen.queryByTestId("planner-distraction-tick")).toBeNull();
    expect(screen.getByTestId("planner-distraction-overlay")).toHaveTextContent(
      /^$/,
    );
  });

  it("maps UTC timestamps to the local planner position", () => {
    const start = "2026-07-08T10:00:00Z";
    const end = "2026-07-08T10:04:00Z";
    const expectedTop =
      new Date(start).getHours() * 96 + (new Date(start).getMinutes() / 30) * 48;

    render(
      <PlannerDistractionOverlay
        segments={[
          makeSegment({
            start,
            end,
          }),
        ]}
      />,
    );

    expect(screen.getByTestId("planner-distraction-tick")).toHaveStyle({
      top: `${expectedTop}px`,
    });
  });
});
