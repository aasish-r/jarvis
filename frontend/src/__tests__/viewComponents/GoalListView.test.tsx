import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ViewComponentHost } from "../../viewComponents/ViewComponentHost";
import "../../viewComponents";

describe("goals.list View Component", () => {
  it("renders goals from a typed payload", () => {
    render(
      <ViewComponentHost
        componentId="goals.list"
        payload={{
          goals: [
            {
              id: "g1",
              name: "Run a marathon",
              why: "Stay healthy",
              status: "active",
              life_area: "personal",
              current_value: 5,
              target_value: 42.2,
              target_unit: "km",
              deadline: "2026-10-01",
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("goals-list-view")).toHaveTextContent(
      "Run a marathon",
    );
    expect(screen.getByText("5 / 42.2 km")).toBeInTheDocument();
    expect(screen.getByText("active")).toBeInTheDocument();
  });

  it("renders an empty state", () => {
    render(<ViewComponentHost componentId="goals.list" payload={{ goals: [] }} />);
    expect(screen.getByText(/No goals to show/i)).toBeInTheDocument();
  });
});
