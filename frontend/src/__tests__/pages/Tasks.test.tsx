import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../../viewComponents/ViewActionsContext";
import type { TaskResponse } from "../../types/tasks";

vi.mock("../../api/tasks", () => ({
  listOpenTasks: vi.fn(),
  listBacklog: vi.fn(),
  listBoardTasks: vi.fn(),
  listWeekTasks: vi.fn(),
  createTask: vi.fn(),
  parseTask: vi.fn(),
  scheduleTask: vi.fn(),
  startTask: vi.fn(),
  completeTask: vi.fn(),
  skipTask: vi.fn(),
  deferTask: vi.fn(),
  getTaskEvents: vi.fn(),
  updateTask: vi.fn(),
  planWeek: vi.fn(),
  getInsights: vi.fn(),
  unscheduleTask: vi.fn(),
  updateGoalStatus: vi.fn(),
  deleteTask: vi.fn(),
  reorderTask: vi.fn(),
}));

vi.mock("../../components/TaskDetailModal", () => ({
  TaskDetailModal: () => <div data-testid="task-detail-modal" />,
}));

vi.mock("../../components/QuickAddModal", () => ({
  QuickAddModal: () => <div data-testid="quick-add-modal" />,
}));

import { listBacklog, listBoardTasks, listOpenTasks } from "../../api/tasks";
import { Tasks } from "../../pages/Tasks";

function makeTask(overrides: Partial<TaskResponse>): TaskResponse {
  return {
    id: "t1",
    user_id: "u1",
    reference_number: 1001,
    title: "Ship the Tasks Workspace",
    description: null,
    priority: 2,
    status: "confirmed",
    due_date: null,
    goal_id: null,
    life_area: "work",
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
    created_at: "2026-09-13T00:00:00Z",
    updated_at: "2026-09-13T00:00:00Z",
    ...overrides,
  };
}

const emptyBoard = {
  pending_review: [],
  confirmed: [],
  scheduled: [],
  in_progress: [],
  done: [],
  skipped: [],
};

function renderPage(
  initialEntry = "/tasks",
  invokeAction: ViewActions["invokeAction"] = vi.fn(async () => ({
    status: "executed",
  })),
) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const actions: ViewActions = {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  };
  return {
    invokeAction,
    ...render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={[initialEntry]}>
          <ViewActionsProvider value={actions}>
            <Routes>
              <Route path="/tasks" element={<Tasks />} />
            </Routes>
          </ViewActionsProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    ),
  };
}

describe("Tasks Workspace", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listBoardTasks).mockResolvedValue({ ...emptyBoard });
    vi.mocked(listBacklog).mockResolvedValue([]);
    vi.mocked(listOpenTasks).mockResolvedValue([]);
  });

  it("composes the registered board view at the workspace route", async () => {
    vi.mocked(listBoardTasks).mockResolvedValue({
      ...emptyBoard,
      confirmed: [makeTask({ id: "b1", title: "Board task" })],
    });

    renderPage("/tasks");

    expect(await screen.findByTestId("tasks-board-view")).toHaveTextContent(
      "Board task",
    );
  });

  it("switches between the list, backlog, and today View Components", async () => {
    vi.mocked(listOpenTasks).mockResolvedValue([
      makeTask({ id: "l1", title: "List task" }),
    ]);
    vi.mocked(listBacklog).mockResolvedValue([
      makeTask({ id: "k1", title: "Backlog task" }),
    ]);
    vi.mocked(listBoardTasks).mockResolvedValue({
      ...emptyBoard,
      scheduled: [
        makeTask({
          id: "t1",
          title: "Today task",
          status: "scheduled",
          scheduled_date: new Date().toISOString().slice(0, 10),
        }),
      ],
    });

    renderPage("/tasks");

    await screen.findByTestId("tasks-board-view");

    fireEvent.click(screen.getByRole("tab", { name: "List" }));
    expect(await screen.findByTestId("tasks-list-view")).toHaveTextContent(
      "List task",
    );

    fireEvent.click(screen.getByRole("tab", { name: "Backlog" }));
    expect(await screen.findByTestId("tasks-backlog-view")).toHaveTextContent(
      "Backlog task",
    );

    fireEvent.click(screen.getByRole("tab", { name: "Today" }));
    expect(await screen.findByTestId("tasks-today-view")).toHaveTextContent(
      "Today task",
    );
  });

  it("deep-links into a selected view via ?view=", async () => {
    vi.mocked(listBacklog).mockResolvedValue([
      makeTask({ id: "k1", title: "Backlog task" }),
    ]);

    renderPage("/tasks?view=backlog");

    expect(await screen.findByTestId("tasks-backlog-view")).toHaveTextContent(
      "Backlog task",
    );
    expect(screen.queryByTestId("tasks-board-view")).not.toBeInTheDocument();
  });

  it("invokes an allowlisted inline action with the task id", async () => {
    vi.mocked(listOpenTasks).mockResolvedValue([
      makeTask({ id: "l1", title: "List task" }),
    ]);

    const { invokeAction } = renderPage("/tasks?view=list");

    fireEvent.click(await screen.findByTestId("task-action-complete-l1"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("tasks.list", "complete", {
        task_id: "l1",
      }),
    );
  });

  it("exposes single-step skip from the pane allowlist", async () => {
    vi.mocked(listOpenTasks).mockResolvedValue([
      makeTask({ id: "l1", title: "List task" }),
    ]);

    const { invokeAction } = renderPage("/tasks?view=list");

    fireEvent.click(await screen.findByTestId("task-action-skip-l1"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("tasks.list", "skip", {
        task_id: "l1",
      }),
    );
  });
});
