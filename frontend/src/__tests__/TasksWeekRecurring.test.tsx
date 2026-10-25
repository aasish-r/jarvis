import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { formatLocalDate } from "../lib/dates";
import type { TaskResponse } from "../types/tasks";

vi.mock("../api/tasks", () => ({
  listBoardTasks: vi.fn(),
  listWeekTasks: vi.fn(),
  parseTaskFilter: vi.fn(),
  reorderTask: vi.fn(),
  scheduleTask: vi.fn(),
  unscheduleTask: vi.fn(),
  updateTask: vi.fn(),
  startTask: vi.fn(),
  skipTask: vi.fn(),
}));

vi.mock("../api/goals", () => ({
  listGoals: vi.fn(),
}));

vi.mock("../components/TaskDetailModal", () => ({
  TaskDetailModal: () => null,
}));
vi.mock("../components/QuickAddModal", () => ({
  QuickAddModal: () => null,
}));

import { listGoals } from "../api/goals";
import { listBoardTasks, listWeekTasks, parseTaskFilter } from "../api/tasks";
import { Tasks } from "../pages/Tasks";

const board = {
  pending_review: [],
  confirmed: [],
  scheduled: [],
  in_progress: [],
  done: [],
  skipped: [],
};

const TODAY = formatLocalDate(new Date());

function task(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return {
    id: "task-1",
    user_id: "user-1",
    reference_number: 1,
    title: "Weekly task",
    description: null,
    priority: 3,
    status: "scheduled",
    due_date: null,
    goal_id: null,
    life_area: "work",
    source_id: null,
    ai_reasoning: null,
    estimated_minutes: null,
    effort_level: null,
    effort_category: null,
    scheduled_date: TODAY,
    scheduled_time: null,
    completed_at: null,
    deferred_count: 0,
    sort_rank: 1,
    comment_count: 0,
    created_at: "",
    updated_at: "",
    ...overrides,
  };
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/tasks"]}>
        <Routes>
          <Route path="/tasks" element={<Tasks />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(listBoardTasks).mockResolvedValue({ data: board, total: null });
  vi.mocked(listGoals).mockResolvedValue([]);
  vi.mocked(parseTaskFilter).mockResolvedValue({});
});

describe("Tasks week view — recurring adherence", () => {
  it("shows a Missed occurrence with a quiet label and no completion checkbox", async () => {
    vi.mocked(listWeekTasks).mockResolvedValue({
      data: [
        task({
          id: "m-1",
          title: "Monday workout",
          status: "skipped",
          missed: true,
          repeat_label: "Daily",
        }),
      ],
      total: null,
    });

    const { container } = renderPage();

    await screen.findByText("Monday workout");
    expect(screen.getByText("Missed")).toBeInTheDocument();
    expect(screen.getByText("↻ Daily")).toBeInTheDocument();

    const title = screen.getByText("Monday workout");
    let wrapper: HTMLElement | null = title;
    while (wrapper && wrapper !== container) {
      if (wrapper.getAttribute("role") === "button" && wrapper.tabIndex === 0)
        break;
      wrapper = wrapper.parentElement;
    }
    expect(wrapper).not.toBeNull();
    // Only the selection control is left: no "complete" affordance on a day the
    // product has already closed.
    expect(wrapper!.querySelectorAll("button")).toHaveLength(1);
  });

  it("keeps hiding a user-skipped row and still includes a done occurrence", async () => {
    vi.mocked(listWeekTasks).mockResolvedValue({
      data: [
        task({ id: "s-1", title: "User skipped", status: "skipped" }),
        task({
          id: "d-1",
          title: "Done workout",
          status: "done",
          repeat_label: "Daily",
        }),
        task({
          id: "o-1",
          title: "Open workout",
          status: "scheduled",
          repeat_label: "Daily",
        }),
      ],
      total: null,
    });

    renderPage();

    await screen.findByText("Done workout");
    expect(screen.getByText("Open workout")).toBeInTheDocument();
    expect(screen.queryByText("User skipped")).not.toBeInTheDocument();
    expect(screen.getAllByText("↻ Daily")).toHaveLength(2);
  });
});
