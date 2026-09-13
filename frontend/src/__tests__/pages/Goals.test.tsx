import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/goals", () => ({
  createGoal: vi.fn(),
  listGoals: vi.fn(),
  updateGoal: vi.fn(),
}));

import { listGoals } from "../../api/goals";
import { Goals } from "../../pages/Goals";
import type { GoalResponse } from "../../types/goals";

function makeGoal(overrides: Partial<GoalResponse>): GoalResponse {
  return {
    id: "g1",
    name: "Parent goal",
    description: null,
    why: "",
    category: null,
    target_value: null,
    current_value: null,
    unit: null,
    deadline: null,
    status: "active",
    created_at: "2026-05-01T00:00:00Z",
    updated_at: "2026-05-01T00:00:00Z",
    life_area: "personal",
    parent_goal_id: null,
    ...overrides,
  };
}

describe("Goals Workspace", () => {
  it("composes the shared goals.list View Component", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g-parent", name: "Parent goal" }),
      makeGoal({ id: "g-inactive", name: "Inactive goal", status: "inactive" }),
    ]);

    render(<Goals />);

    const list = await screen.findByTestId("goals-list-view");
    expect(list).toHaveTextContent("Parent goal");
    expect(list).toHaveTextContent("Inactive goal");
  });

  it("opens the heavy edit form for a goal", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g1", name: "Parent goal" }),
    ]);

    render(<Goals />);

    fireEvent.click(await screen.findByTestId("goal-action-edit-g1"));

    expect(await screen.findByDisplayValue("Parent goal")).toBeInTheDocument();
  });
});
