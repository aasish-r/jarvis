import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import {
  GoalWorkspaceList,
  type WorkspaceGoal,
} from "../../components/GoalWorkspaceList";

function goal(overrides: Partial<WorkspaceGoal>): WorkspaceGoal {
  return {
    id: "g1",
    name: "Goal",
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
    commitments: [],
    ...overrides,
  };
}

const habit = (done: number) => ({
  series_id: "s",
  goal_id: "g1",
  title: "H",
  cadence: "Daily",
  since: "2026-10-01",
  stopped_at: null,
  planned_this_week: 7,
  done_this_week: done,
  left_this_week: 7 - done,
  states: [],
});

describe("GoalWorkspaceList", () => {
  it("summarises habit completions, else the target, else nothing", () => {
    render(
      <GoalWorkspaceList
        goals={[
          goal({ id: "a", name: "A", commitments: [habit(3)] }),
          goal({ id: "b", name: "B", commitments: [habit(1)] }),
          goal({
            id: "c",
            name: "C",
            commitments: [habit(0)],
            target_value: 10,
            current_value: 4,
            unit: "km",
          }),
          goal({ id: "d", name: "D", commitments: [habit(0)] }),
        ]}
        selectedId={null}
        onSelect={vi.fn()}
        onNew={vi.fn()}
      />,
    );
    expect(screen.getByTestId("goal-row-a")).toHaveTextContent(
      "3 habit completions this week",
    );
    expect(screen.getByTestId("goal-row-b")).toHaveTextContent(
      "1 habit completion this week",
    );
    expect(screen.getByTestId("goal-row-c")).toHaveTextContent("4 / 10 km");
    expect(screen.getByTestId("goal-row-d")).toHaveTextContent(/^D/);
    expect(screen.getByTestId("goal-row-d")).not.toHaveTextContent("this week");
  });

  it("indents sub-goals, marks the selection and reports selects and new", () => {
    const onSelect = vi.fn();
    const onNew = vi.fn();
    render(
      <GoalWorkspaceList
        goals={[
          goal({ id: "p", name: "Parent" }),
          goal({ id: "c", name: "Child", parent_goal_id: "p" }),
        ]}
        selectedId="c"
        onSelect={onSelect}
        onNew={onNew}
      />,
    );

    expect(screen.getByTestId("goal-children-p")).toHaveTextContent("Child");
    expect(screen.getByTestId("goal-row-c")).toHaveAttribute(
      "aria-current",
      "true",
    );
    fireEvent.click(screen.getByTestId("goal-row-p"));
    expect(onSelect).toHaveBeenCalledWith("p");
    fireEvent.click(screen.getByRole("button", { name: "+ New goal" }));
    expect(onNew).toHaveBeenCalled();
  });
});
