import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TaskLinkPicker } from "../../components/TaskLinkPicker";
import type { PlannerTaskSummary } from "../../types/api";

function makeTask(
  overrides: Partial<PlannerTaskSummary> & { id: string; title: string },
): PlannerTaskSummary {
  return {
    priority: 3,
    effort_category: null,
    goal_id: null,
    due_date: null,
    estimated_minutes: null,
    completed_at: null,
    ...overrides,
  };
}

const TASKS: PlannerTaskSummary[] = [
  makeTask({ id: "t1", title: "Refactor migration script", priority: 2 }),
  makeTask({ id: "t2", title: "Refactor calendar grid", priority: 3 }),
  makeTask({ id: "t3", title: "Refresh prod backups", priority: 1 }),
  makeTask({ id: "t4", title: "Write changelog", priority: 4 }),
];

describe("TaskLinkPicker", () => {
  it("filters dropdown by case-insensitive title substring", () => {
    render(
      <TaskLinkPicker
        tasks={TASKS}
        selectedIds={[]}
        onChange={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByPlaceholderText("Search tasks…"), {
      target: { value: "ref" },
    });

    expect(screen.getByText("Refactor migration script")).toBeInTheDocument();
    expect(screen.getByText("Refactor calendar grid")).toBeInTheDocument();
    expect(screen.getByText("Refresh prod backups")).toBeInTheDocument();
    expect(screen.queryByText("Write changelog")).not.toBeInTheDocument();
  });

  it("shows top tasks (by priority) when search is empty", () => {
    render(
      <TaskLinkPicker
        tasks={TASKS}
        selectedIds={[]}
        onChange={vi.fn()}
      />,
    );

    expect(screen.getByText("Refresh prod backups")).toBeInTheDocument();
    expect(screen.getByText("Refactor migration script")).toBeInTheDocument();
  });

  it("shows 'No tasks match' when search yields nothing", () => {
    render(
      <TaskLinkPicker
        tasks={TASKS}
        selectedIds={[]}
        onChange={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByPlaceholderText("Search tasks…"), {
      target: { value: "zzz" },
    });

    expect(screen.getByText("No tasks match")).toBeInTheDocument();
  });

  it("renders selected tasks as chips and fires onChange when removing a chip", () => {
    const handleChange = vi.fn();

    render(
      <TaskLinkPicker
        tasks={TASKS}
        selectedIds={["t1", "t3"]}
        onChange={handleChange}
      />,
    );

    expect(screen.getByText("Refactor migration script")).toBeInTheDocument();
    expect(screen.getByText("Refresh prod backups")).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: "Unlink Refactor migration script" }),
    );

    expect(handleChange).toHaveBeenCalledWith(["t3"]);
  });

  it("adds a task to the chip row when a dropdown row is clicked", () => {
    const handleChange = vi.fn();

    render(
      <TaskLinkPicker
        tasks={TASKS}
        selectedIds={[]}
        onChange={handleChange}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: /Refactor calendar grid/ }),
    );

    expect(handleChange).toHaveBeenCalledWith(["t2"]);
  });

  it("hides already-selected tasks from the dropdown", () => {
    render(
      <TaskLinkPicker
        tasks={TASKS}
        selectedIds={["t1"]}
        onChange={vi.fn()}
      />,
    );

    expect(screen.queryAllByText("Refactor migration script")).toHaveLength(1);
    expect(
      screen.getByRole("button", { name: "Unlink Refactor migration script" }),
    ).toBeInTheDocument();
  });

  it("marks tasks linked to other slots with 'linked elsewhere'", () => {
    render(
      <TaskLinkPicker
        tasks={TASKS}
        selectedIds={[]}
        onChange={vi.fn()}
        otherLinkedIds={new Set(["t2"])}
      />,
    );

    fireEvent.change(screen.getByPlaceholderText("Search tasks…"), {
      target: { value: "calendar" },
    });

    expect(screen.getByText("linked elsewhere")).toBeInTheDocument();
  });
});
