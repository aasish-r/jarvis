import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import "../index";
import { ViewComponentHost } from "../ViewComponentHost";

const nestedGoals = {
  goals: [
    { id: "g-parent", name: "Parent goal", status: "active" },
    {
      id: "g-child",
      name: "Child goal",
      status: "active",
      parent_goal_id: "g-parent",
    },
  ],
};

describe("ViewComponentHost", () => {
  it("falls back to text when the component id is unknown", () => {
    render(<ViewComponentHost componentId="unknown.view" payload={{}} />);
    expect(screen.getByText(/isn't available/i)).toBeInTheDocument();
  });

  it("injects the workspace affordances in the workspace form", () => {
    render(
      <ViewComponentHost
        form="workspace"
        componentId="goals.list"
        payload={nestedGoals}
        nested
        onEdit={vi.fn()}
        onActionComplete={vi.fn()}
      />,
    );

    expect(screen.getByTestId("goal-action-edit-g-parent")).toBeInTheDocument();
    expect(screen.getByTestId("goal-children-g-parent")).toBeInTheDocument();
  });

  it("omits the workspace affordances in the pane form", () => {
    render(
      <ViewComponentHost
        componentId="goals.list"
        payload={nestedGoals}
        nested
        onEdit={vi.fn()}
      />,
    );

    expect(
      screen.queryByTestId("goal-action-edit-g-parent"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("goal-children-g-parent"),
    ).not.toBeInTheDocument();
  });
});
