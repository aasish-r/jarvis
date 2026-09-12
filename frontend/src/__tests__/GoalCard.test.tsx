import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { GoalCard } from "../components/GoalCard";
import type { GoalResponse } from "../types/goals";

function makeGoal(overrides: Partial<GoalResponse>): GoalResponse {
  return {
    id: "g1",
    name: "Run a marathon",
    description: "26.2 miles",
    why: "",
    category: "fitness",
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

describe("GoalCard", () => {
  it("renders why as italic quote when present", () => {
    render(
      <GoalCard
        goal={makeGoal({ why: "I turn 35 next year" })}
        allGoals={[]}
        isExpanded={false}
        onExpand={vi.fn()}
        onCollapse={vi.fn()}
        onSave={vi.fn()}
      />,
    );
    expect(screen.getByText(/I turn 35 next year/)).toBeInTheDocument();
  });

  it("shows the life area chip and a cross-area parent cue", () => {
    render(
      <GoalCard
        goal={makeGoal({ life_area: "personal", parent_goal_id: "g-parent" })}
        allGoals={[]}
        parentGoal={makeGoal({
          id: "g-parent",
          name: "Promotion readiness",
          life_area: "work",
        })}
        isExpanded={false}
        onExpand={vi.fn()}
        onCollapse={vi.fn()}
        onSave={vi.fn()}
      />,
    );

    expect(screen.getByText("Personal")).toBeInTheDocument();
    expect(
      screen.getByText(/sub-goal of promotion readiness/i),
    ).toBeInTheDocument();
    expect(screen.getByText("Work")).toBeInTheDocument();
  });

  it("renders subtle prompt when why is empty", () => {
    render(
      <GoalCard
        goal={makeGoal({ why: "" })}
        allGoals={[]}
        isExpanded={false}
        onExpand={vi.fn()}
        onCollapse={vi.fn()}
        onSave={vi.fn()}
      />,
    );
    expect(screen.getByText(/why does this matter/i)).toBeInTheDocument();
  });

  it("calls onExpand when collapsed card is clicked", () => {
    const onExpand = vi.fn();
    render(
      <GoalCard
        goal={makeGoal({})}
        allGoals={[]}
        isExpanded={false}
        onExpand={onExpand}
        onCollapse={vi.fn()}
        onSave={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByText("Run a marathon"));
    expect(onExpand).toHaveBeenCalled();
  });

  it("save calls onSave with patched fields", () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(
      <GoalCard
        goal={makeGoal({ why: "old why" })}
        allGoals={[]}
        isExpanded={true}
        onExpand={vi.fn()}
        onCollapse={vi.fn()}
        onSave={onSave}
      />,
    );
    const whyBox = screen.getByDisplayValue("old why");
    fireEvent.change(whyBox, { target: { value: "new why" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    expect(onSave).toHaveBeenCalledWith({
      name: "Run a marathon",
      description: "26.2 miles",
      why: "new why",
      life_area: "personal",
      parent_goal_id: null,
    });
  });

  it("cancel discards edits and calls onCollapse", () => {
    const onCollapse = vi.fn();
    render(
      <GoalCard
        goal={makeGoal({ why: "old why" })}
        allGoals={[]}
        isExpanded={true}
        onExpand={vi.fn()}
        onCollapse={onCollapse}
        onSave={vi.fn()}
      />,
    );
    const whyBox = screen.getByDisplayValue("old why");
    fireEvent.change(whyBox, { target: { value: "changed" } });
    fireEvent.click(screen.getByRole("button", { name: /cancel/i }));
    expect(onCollapse).toHaveBeenCalled();
  });
});
