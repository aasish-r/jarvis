import type { ReactNode } from "react";
import { act, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TaskBoardView } from "../viewComponents/TaskBoardView";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../viewComponents/ViewActionsContext";
import type { BoardTasks, TaskResponse } from "../types/tasks";

vi.mock("../api/tasks", () => ({
  listBoardTasks: vi.fn(),
  updateTask: vi.fn(),
  scheduleTask: vi.fn(),
  skipTask: vi.fn(),
  startTask: vi.fn(),
  reorderTask: vi.fn(),
}));

const dnd = vi.hoisted(() => ({
  onDragEnd: null as ((event: unknown) => void) | null,
}));

vi.mock("../components/WorkspaceDnd", () => ({
  WorkspaceDnd: ({
    children,
    onDragEnd,
  }: {
    children: ReactNode;
    onDragEnd: (event: unknown) => void;
  }) => {
    dnd.onDragEnd = onDragEnd;
    return <>{children}</>;
  },
}));

function makeTask(overrides: Partial<TaskResponse>): TaskResponse {
  return {
    id: "t-" + Math.random().toString(36).slice(2),
    user_id: "u1",
    reference_number: 1000,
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
    sort_rank: 1024,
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
    <TaskBoardView
      payload={{ board }}
      onOpenDetail={vi.fn()}
      onActionComplete={vi.fn()}
    />,
  );
}

function renderWorkspaceBoard(
  board: BoardTasks,
  invokeAction: ViewActions["invokeAction"],
) {
  const actions: ViewActions = {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  };
  render(
    <ViewActionsProvider value={actions}>
      <TaskBoardView
        payload={{ board }}
        componentId="tasks.board"
        actions={{ start: { capability: "tasks.start", label: "Start" } }}
        onOpenDetail={vi.fn()}
        onActionComplete={vi.fn()}
      />
    </ViewActionsProvider>,
  );
  return invokeAction;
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

  // ---- Priority-dominant sort contract (06-01 / D-03) ----

  it("sorts the confirmed column by priority asc then sort_rank asc", () => {
    const lowPrioOld = makeTask({
      title: "P5_OLD",
      status: "confirmed",
      priority: 5,
      sort_rank: 2048,
    });
    const lowPrioNew = makeTask({
      title: "P5_NEW",
      status: "confirmed",
      priority: 5,
      sort_rank: 1024,
    });
    const highPrioOld = makeTask({
      title: "P1_OLD",
      status: "confirmed",
      priority: 1,
      sort_rank: 1024,
    });
    renderBoard({
      ...emptyBoard,
      confirmed: [lowPrioOld, lowPrioNew, highPrioOld],
    });
    const rows = screen.getAllByText(/P[15]_(OLD|NEW)/);
    expect(rows.map((r) => r.textContent)).toEqual([
      "P1_OLD",
      "P5_NEW",
      "P5_OLD",
    ]);
  });

  it("sorts the in_progress column by priority asc then sort_rank asc", () => {
    const a = makeTask({
      title: "P3_OLD",
      status: "in_progress",
      priority: 3,
      sort_rank: 2048,
    });
    const b = makeTask({
      title: "P3_NEW",
      status: "in_progress",
      priority: 3,
      sort_rank: 1024,
    });
    const c = makeTask({
      title: "P1_OLD",
      status: "in_progress",
      priority: 1,
      sort_rank: 1024,
    });
    renderBoard({ ...emptyBoard, in_progress: [a, b, c] });
    const rows = screen.getAllByText(/P[13]_(OLD|NEW)/);
    expect(rows.map((r) => r.textContent)).toEqual([
      "P1_OLD",
      "P3_NEW",
      "P3_OLD",
    ]);
  });

  it("sorts the done column by priority asc then sort_rank asc", () => {
    const a = makeTask({
      title: "P5_OLD",
      status: "done",
      priority: 5,
      sort_rank: 2048,
      completed_at: "2026-04-01T00:00:00Z",
    });
    const b = makeTask({
      title: "P5_NEW",
      status: "done",
      priority: 5,
      sort_rank: 1024,
      completed_at: "2026-05-15T00:00:00Z",
    });
    const c = makeTask({
      title: "P2_OLD",
      status: "done",
      priority: 2,
      sort_rank: 1024,
      completed_at: "2026-04-01T00:00:00Z",
    });
    renderBoard({ ...emptyBoard, done: [a, b, c] });
    const rows = screen.getAllByText(/P[25]_(OLD|NEW)/);
    expect(rows.map((r) => r.textContent)).toEqual([
      "P2_OLD",
      "P5_NEW",
      "P5_OLD",
    ]);
  });

  it("sorts the skipped column by priority asc then sort_rank asc", () => {
    const a = makeTask({
      title: "P4_OLD",
      status: "skipped",
      priority: 4,
      sort_rank: 2048,
    });
    const b = makeTask({
      title: "P4_NEW",
      status: "skipped",
      priority: 4,
      sort_rank: 1024,
    });
    const c = makeTask({
      title: "P1_OLD",
      status: "skipped",
      priority: 1,
      sort_rank: 1024,
    });
    renderBoard({ ...emptyBoard, skipped: [a, b, c] });
    const rows = screen.getAllByText(/P[14]_(OLD|NEW)/);
    expect(rows.map((r) => r.textContent)).toEqual([
      "P1_OLD",
      "P4_NEW",
      "P4_OLD",
    ]);
  });

  it("scheduled column: overdue floats above non-overdue regardless of priority; priority is primary sort within upcoming", () => {
    // overdue P5 should still appear above an upcoming P1 (overdue-first contract)
    const overdueLowPrio = makeTask({
      title: "OVERDUE_P5",
      status: "scheduled",
      priority: 5,
      scheduled_date: "2000-01-01",
    });
    // upcoming tasks with mixed priorities — priority should dominate
    const upcomingP3Earlier = makeTask({
      title: "UPCOMING_P3_EARLIER",
      status: "scheduled",
      priority: 3,
      scheduled_date: "2099-01-01",
    });
    const upcomingP1Later = makeTask({
      title: "UPCOMING_P1_LATER",
      status: "scheduled",
      priority: 1,
      scheduled_date: "2099-12-01",
    });
    renderBoard({
      ...emptyBoard,
      scheduled: [upcomingP3Earlier, upcomingP1Later, overdueLowPrio],
    });
    const rows = screen.getAllByText(
      /OVERDUE_P5|UPCOMING_P[13]_(EARLIER|LATER)/,
    );
    expect(rows.map((r) => r.textContent)).toEqual([
      "OVERDUE_P5",
      "UPCOMING_P1_LATER",
      "UPCOMING_P3_EARLIER",
    ]);
  });

  it("overdue tasks ordered by priority then sort_rank", () => {
    const overdueP4 = makeTask({
      title: "OVERDUE_P4",
      status: "scheduled",
      priority: 4,
      sort_rank: 1024,
      scheduled_date: "2000-05-04",
    });
    const overdueP3 = makeTask({
      title: "OVERDUE_P3",
      status: "scheduled",
      priority: 3,
      sort_rank: 1024,
      scheduled_date: "2000-05-04",
    });
    const overdueP1Later = makeTask({
      title: "OVERDUE_P1_LATER",
      status: "scheduled",
      priority: 1,
      sort_rank: 1024,
      scheduled_date: "2000-05-05",
    });
    renderBoard({
      ...emptyBoard,
      scheduled: [overdueP4, overdueP1Later, overdueP3],
    });
    const rows = screen.getAllByText(/OVERDUE_P[134](_LATER)?/);
    expect(rows.map((r) => r.textContent)).toEqual([
      "OVERDUE_P1_LATER",
      "OVERDUE_P3",
      "OVERDUE_P4",
    ]);
  });

  it("sorts confirmed column by (priority, sort_rank) regardless of creation order", () => {
    const board: BoardTasks = {
      ...emptyBoard,
      confirmed: [
        makeTask({ id: "a", title: "A", priority: 3, sort_rank: 1024 }),
        makeTask({ id: "b", title: "B", priority: 1, sort_rank: 2048 }),
        makeTask({ id: "c", title: "C", priority: 1, sort_rank: 1024 }),
      ],
    };
    renderBoard(board);
    const cards = screen.getAllByText(/^[ABC]$/);
    expect(cards.map((c) => c.textContent)).toEqual(["C", "B", "A"]);
  });

  it("routes the in-progress move through the board's start capability", async () => {
    const task = makeTask({ title: "Move me", status: "scheduled" });
    const invokeAction = vi.fn(async () => ({ status: "executed" }));
    renderWorkspaceBoard({ ...emptyBoard, scheduled: [task] }, invokeAction);

    await act(async () => {
      dnd.onDragEnd?.({
        active: {
          data: { current: { task, fromColumn: "scheduled" } },
          rect: { current: { translated: null, initial: null } },
        },
        over: { data: { current: { columnStatus: "in_progress" } } },
      });
    });

    expect(invokeAction).toHaveBeenCalledWith("tasks.board", "start", {
      task_id: task.id,
    });
  });
});
