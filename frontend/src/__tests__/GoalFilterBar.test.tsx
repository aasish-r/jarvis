import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../hooks/useGoals", () => ({
  useGoals: vi.fn(),
}));

import { GoalFilterBar } from "../components/GoalFilterBar";
import { useGoals } from "../hooks/useGoals";
import type { Goal } from "../types/api";

function makeGoal(overrides: Partial<Goal>): Goal {
  return {
    id: "g-" + Math.random().toString(36).slice(2),
    name: "A goal",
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
    ...overrides,
  };
}

function mockGoals(goals: Goal[]) {
  vi.mocked(useGoals).mockReturnValue({
    data: goals,
    isLoading: false,
  } as unknown as ReturnType<typeof useGoals>);
}

describe("GoalFilterBar", () => {
  beforeEach(() => {
    vi.mocked(useGoals).mockReset();
  });

  it('renders "All goals" by default', () => {
    mockGoals([
      makeGoal({ id: "g1", name: "Marathon" }),
      makeGoal({ id: "g2", name: "Read 24 books" }),
    ]);
    render(<GoalFilterBar value={null} onChange={vi.fn()} />);
    const trigger = screen.getByRole("button", {
      name: /filter tasks by goal/i,
    });
    expect(trigger.textContent).toBe("All goals");
  });

  it("selecting a goal calls onChange with id", () => {
    mockGoals([
      makeGoal({ id: "g1", name: "Marathon" }),
      makeGoal({ id: "g2", name: "Read 24 books" }),
    ]);
    const onChange = vi.fn();
    render(<GoalFilterBar value={null} onChange={onChange} />);
    fireEvent.click(
      screen.getByRole("button", { name: /filter tasks by goal/i }),
    );
    fireEvent.click(screen.getByText("Read 24 books"));
    expect(onChange).toHaveBeenCalledWith("g2");
  });

  it("excludes goals where status === 'completed'", () => {
    mockGoals([
      makeGoal({ id: "g1", name: "Active goal", status: "active" }),
      makeGoal({ id: "g2", name: "Done goal", status: "completed" }),
    ]);
    render(<GoalFilterBar value={null} onChange={vi.fn()} />);
    fireEvent.click(
      screen.getByRole("button", { name: /filter tasks by goal/i }),
    );
    expect(screen.getByText("Active goal")).toBeInTheDocument();
    expect(screen.queryByText("Done goal")).not.toBeInTheDocument();
  });
});
