import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TaskBoard } from "../components/TaskBoard";
import type { BoardTasks, Task } from "../types/api";

vi.mock("../api/tasks", () => ({
  listBoardTasks: vi.fn(),
  updateTask: vi.fn(),
  scheduleTask: vi.fn(),
  skipTask: vi.fn(),
}));

function makeTask(overrides: Partial<Task>): Task {
  return {
    id: "t-" + Math.random().toString(36).slice(2),
    user_id: "u1",
    title: "Task",
    description: null,
    priority: 3,
    status: "confirmed",
    due_date: null,
    goal_id: null,
    source_id: null,
    ai_reasoning: null,
    estimated_minutes: null,
    effort_level: null,
    effort_category: null,
    scheduled_date: null,
    scheduled_time: null,
    completed_at: null,
    deferred_count: 0,
    comment_count: 0,
    created_at: "2026-05-01T00:00:00Z",
    updated_at: "2026-05-01T00:00:00Z",
    ...overrides,
  };
}

const emptyBoard: BoardTasks = {
  pending_review: [],
  confirmed: [],
  scheduled: [],
  in_progress: [],
  done: [],
  skipped: [],
};

function renderBoard(board: BoardTasks) {
  return render(
    <TaskBoard
      board={board}
      setBoard={vi.fn()}
      loading={false}
      refresh={vi.fn().mockResolvedValue(undefined)}
      onOpenDetail={vi.fn()}
    />,
  );
}

describe("TaskBoard", () => {
  it("renders six column labels", () => {
    renderBoard(emptyBoard);
    expect(screen.getByText("Pending review")).toBeInTheDocument();
    expect(screen.getByText("Backlog")).toBeInTheDocument();
    expect(screen.getByText("Scheduled")).toBeInTheDocument();
    expect(screen.getByText("In progress")).toBeInTheDocument();
    expect(screen.getByText("Done")).toBeInTheDocument();
    expect(screen.getByText("Skipped")).toBeInTheDocument();
  });

  it("shows overdue count in Scheduled column header", () => {
    const overdue = makeTask({
      title: "Was due",
      status: "scheduled",
      scheduled_date: "2000-01-01",
    });
    const upcoming = makeTask({
      title: "Upcoming",
      status: "scheduled",
      scheduled_date: "2099-01-01",
    });
    renderBoard({ ...emptyBoard, scheduled: [overdue, upcoming] });
    expect(screen.getByText(/2 \(1 overdue\)/)).toBeInTheDocument();
  });

  it("sorts overdue tasks to the top of the Scheduled column", () => {
    const overdue = makeTask({
      title: "OVERDUE",
      status: "scheduled",
      scheduled_date: "2000-01-01",
    });
    const upcoming = makeTask({
      title: "UPCOMING",
      status: "scheduled",
      scheduled_date: "2099-01-01",
    });
    renderBoard({ ...emptyBoard, scheduled: [upcoming, overdue] });
    const all = screen.getAllByText(/OVERDUE|UPCOMING/);
    expect(all[0].textContent).toBe("OVERDUE");
    expect(all[1].textContent).toBe("UPCOMING");
  });

  it("renders 'No tasks' placeholder for empty columns", () => {
    renderBoard(emptyBoard);
    expect(screen.getAllByText("No tasks").length).toBeGreaterThan(0);
  });
});
