import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CreateGoalForm } from "../components/CreateGoalForm";
import type { GoalResponse } from "../types/goals";

function makeGoal(overrides: Partial<GoalResponse>): GoalResponse {
  return {
    id: "g1",
    name: "Existing goal",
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

describe("CreateGoalForm", () => {
  it("submits name and why", () => {
    const onSubmit = vi.fn();
    render(<CreateGoalForm onSubmit={onSubmit} onCancel={vi.fn()} />);

    fireEvent.change(screen.getByPlaceholderText(/working toward/i), {
      target: { value: "Run a marathon" },
    });
    fireEvent.change(screen.getByPlaceholderText(/matter/i), {
      target: { value: "turning 35" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create goal/i }));

    expect(onSubmit).toHaveBeenCalledWith({
      name: "Run a marathon",
      why: "turning 35",
      life_area: "personal",
      parent_goal_id: null,
    });
  });

  it("defaults life area from the selected parent but keeps it editable", () => {
    const onSubmit = vi.fn();
    render(
      <CreateGoalForm
        onSubmit={onSubmit}
        onCancel={vi.fn()}
        goals={[
          makeGoal({ id: "g-parent", name: "Parent goal", life_area: "work" }),
          makeGoal({
            id: "g-sibling",
            name: "Sibling goal",
            life_area: "personal",
            parent_goal_id: null,
          }),
        ]}
      />,
    );

    fireEvent.change(screen.getByPlaceholderText(/working toward/i), {
      target: { value: "Ship the feature" },
    });
    fireEvent.change(screen.getByPlaceholderText(/matter/i), {
      target: { value: "launch week" },
    });
    fireEvent.change(screen.getByLabelText(/parent goal/i), {
      target: { value: "g-parent" },
    });
    fireEvent.change(screen.getByLabelText(/life area/i), {
      target: { value: "personal" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create goal/i }));

    expect(onSubmit).toHaveBeenCalledWith({
      name: "Ship the feature",
      why: "launch week",
      life_area: "personal",
      parent_goal_id: "g-parent",
    });
  });

  it("disables submit when name is empty even if why is filled", () => {
    const onSubmit = vi.fn();
    render(<CreateGoalForm onSubmit={onSubmit} onCancel={vi.fn()} />);
    fireEvent.change(screen.getByPlaceholderText(/matter/i), {
      target: { value: "only the why" },
    });
    const btn = screen.getByRole("button", { name: /create goal/i });
    expect(btn).toBeDisabled();
  });

  it("calls onCancel on Escape", () => {
    const onCancel = vi.fn();
    render(<CreateGoalForm onSubmit={vi.fn()} onCancel={onCancel} />);
    fireEvent.keyDown(screen.getByPlaceholderText(/working toward/i), {
      key: "Escape",
    });
    expect(onCancel).toHaveBeenCalled();
  });
});
