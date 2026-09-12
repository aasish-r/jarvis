import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/goals", () => ({
  createGoal: vi.fn(),
  listGoals: vi.fn(),
  updateGoal: vi.fn(),
}));

vi.mock("../../api/client", () => ({
  default: {
    patch: vi.fn(),
  },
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

describe("Goals page", () => {
  it("renders parent goals before their children with the child indented beneath", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({
        id: "g-child",
        name: "Child goal",
        parent_goal_id: "g-parent",
      }),
      makeGoal({ id: "g-parent", name: "Parent goal" }),
      makeGoal({
        id: "g-inactive",
        name: "Inactive goal",
        status: "inactive",
      }),
    ]);

    render(<Goals />);

    const parentTitle = await screen.findByText("Parent goal");
    const childTitle = await screen.findByText("Child goal");

    expect(
      parentTitle.compareDocumentPosition(childTitle) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).not.toBe(0);
    expect(childTitle.closest("button")?.parentElement?.className).toContain(
      "ml-4",
    );
    expect(screen.getByText("Inactive goal")).toBeInTheDocument();
  });
});
