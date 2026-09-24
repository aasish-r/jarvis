import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { formatLocalDate, getMonday } from "../../lib/dates";
import type { GoalResponse } from "../../types/goals";
import type { TaskResponse } from "../../types/tasks";

vi.mock("../../api/tasks", () => ({
  listBoardTasks: vi.fn(),
  listWeekTasks: vi.fn(),
  reorderTask: vi.fn(),
  scheduleTask: vi.fn(),
  unscheduleTask: vi.fn(),
  updateTask: vi.fn(),
  startTask: vi.fn(),
  skipTask: vi.fn(),
}));

vi.mock("../../api/goals", () => ({
  listGoals: vi.fn(),
}));

vi.mock("../../components/TaskDetailModal", () => ({
  TaskDetailModal: () => null,
}));
vi.mock("../../components/QuickAddModal", () => ({
  QuickAddModal: () => null,
}));

import { listGoals } from "../../api/goals";
import { listBoardTasks, listWeekTasks } from "../../api/tasks";
import { Tasks } from "../../pages/Tasks";

const board = {
  pending_review: [],
  confirmed: [],
  scheduled: [],
  in_progress: [],
  done: [],
  skipped: [],
};

const WEEK_START = formatLocalDate(getMonday(new Date()));
const TODAY = formatLocalDate(new Date());

function isoAddDays(iso: string, days: number): string {
  const date = new Date(iso + "T12:00:00");
  date.setDate(date.getDate() + days);
  return formatLocalDate(date);
}

function task(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return {
    id: "task-1",
    user_id: "user-1",
    reference_number: 1,
    title: "Weekly task",
    description: null,
    priority: 1,
    status: "confirmed",
    due_date: null,
    goal_id: null,
    life_area: "work",
    source_id: null,
    ai_reasoning: null,
    estimated_minutes: null,
    effort_level: null,
    effort_category: null,
    scheduled_date: new Date().toISOString().slice(0, 10),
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

function goal(overrides: Partial<GoalResponse> = {}): GoalResponse {
  return {
    id: "goal-1",
    name: "Ship it",
    description: null,
    why: "",
    category: null,
    life_area: "work",
    target_value: null,
    current_value: null,
    unit: null,
    deadline: null,
    status: "active",
    created_at: "",
    updated_at: "",
    ...overrides,
  };
}

function LocationProbe() {
  return <div data-testid="location-search">{useLocation().search}</div>;
}

function renderPage(entry = "/tasks") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[entry]}>
        <Routes>
          <Route
            path="/tasks"
            element={
              <>
                <Tasks />
                <LocationProbe />
              </>
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Tasks", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listBoardTasks).mockResolvedValue({ data: board, total: null });
    vi.mocked(listGoals).mockResolvedValue([goal()]);
    vi.mocked(listWeekTasks).mockResolvedValue({
      data: [task()],
      total: null,
    });
  });

  it("defaults to the Week with its filters", async () => {
    renderPage();

    expect(screen.getByRole("tab", { name: "Week" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(await screen.findByText("Weekly task")).toBeVisible();
    expect(screen.getByRole("button", { name: "Work" })).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Filter tasks by goal" }),
    ).toBeVisible();
    expect(screen.getByLabelText("Search tasks")).toBeVisible();
  });

  it("keeps Board as an explicit workspace view", async () => {
    vi.mocked(listBoardTasks).mockResolvedValue({
      data: {
        ...board,
        confirmed: [
          task({ id: "board-1", title: "Board task", scheduled_date: null }),
        ],
      },
      total: null,
    });
    renderPage("/tasks?view=board");

    expect(screen.getByRole("tab", { name: "Board" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(await screen.findByTestId("tasks-board-view")).toHaveTextContent(
      "Board task",
    );
  });

  it("switches from Week to Board", async () => {
    renderPage();
    fireEvent.click(screen.getByRole("tab", { name: "Board" }));

    expect(await screen.findByTestId("tasks-board-view")).toBeInTheDocument();
  });

  it("narrows with a priority and keeps it in the URL", async () => {
    renderPage("/tasks?view=board");
    await screen.findByTestId("tasks-board-view");

    fireEvent.click(screen.getByRole("button", { name: "Priority" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "P2" }));

    await waitFor(() =>
      expect(listBoardTasks).toHaveBeenCalledWith({ priority: 2 }),
    );
    expect(screen.getByTestId("location-search").textContent).toContain(
      "priority=2",
    );
  });

  it("shows the active priority and clears it from the summary", async () => {
    renderPage("/tasks?view=board&priority=2");
    await screen.findByTestId("tasks-board-view");

    await waitFor(() =>
      expect(listBoardTasks).toHaveBeenCalledWith({ priority: 2 }),
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Remove Priority: P2" }),
    );

    await waitFor(() =>
      expect(listBoardTasks).toHaveBeenLastCalledWith(undefined),
    );
    expect(
      screen.queryByRole("button", { name: "Remove Priority: P2" }),
    ).not.toBeInTheDocument();
    expect(screen.getByTestId("location-search").textContent).not.toContain(
      "priority=2",
    );
  });

  it("sends the selected life area to the server and into the URL", async () => {
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.click(screen.getByRole("button", { name: "Work" }));

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        life_area: "work",
      }),
    );
    expect(screen.getByTestId("location-search").textContent).toContain(
      "area=work",
    );
  });

  it("clears the life area from the summary", async () => {
    renderPage("/tasks?area=work");

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenCalledWith(WEEK_START, {
        life_area: "work",
      }),
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Remove Life area: Work" }),
    );

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, undefined),
    );
    expect(screen.getByTestId("location-search").textContent).not.toContain(
      "area=",
    );
  });

  it("sends the selected goal to the server and into the URL", async () => {
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.click(
      screen.getByRole("button", { name: "Filter tasks by goal" }),
    );
    fireEvent.click(await screen.findByText("Ship it"));

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        goal_id: "goal-1",
      }),
    );
    expect(screen.getByTestId("location-search").textContent).toContain(
      "goal=goal-1",
    );
  });

  it("clears the goal from the summary", async () => {
    renderPage("/tasks?goal=goal-1");

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenCalledWith(WEEK_START, {
        goal_id: "goal-1",
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: /Remove Goal/ }));

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, undefined),
    );
    expect(screen.getByTestId("location-search").textContent).not.toContain(
      "goal=",
    );
  });

  it("sends a due preset to the server and into the URL", async () => {
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.click(screen.getByRole("button", { name: "Due" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Due: Overdue" }));

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        due_before: TODAY,
      }),
    );
    expect(screen.getByTestId("location-search").textContent).toContain(
      "due=overdue",
    );
  });

  it("maps the due-today preset to a one-day window", async () => {
    renderPage("/tasks?due=today");

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        due_after: TODAY,
        due_before: isoAddDays(TODAY, 1),
      }),
    );
  });

  it("maps the unscheduled preset to the unscheduled flag", async () => {
    renderPage("/tasks?due=unscheduled");

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        unscheduled: true,
      }),
    );
  });

  it("clears the due preset from the summary", async () => {
    renderPage("/tasks?due=overdue");

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenCalledWith(WEEK_START, {
        due_before: TODAY,
      }),
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Remove Due: Overdue" }),
    );

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, undefined),
    );
    expect(screen.getByTestId("location-search").textContent).not.toContain(
      "due=",
    );
  });

  it("debounces typing into a q request and persists it in the URL", async () => {
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.change(screen.getByLabelText("Search tasks"), {
      target: { value: "retro" },
    });

    expect(screen.getByTestId("location-search").textContent).toContain(
      "q=retro",
    );
    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        q: "retro",
      }),
    );
  });

  it("clears the search term from the summary", async () => {
    renderPage("/tasks?q=retro");

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenCalledWith(WEEK_START, { q: "retro" }),
    );

    fireEvent.click(screen.getByRole("button", { name: /Remove Search/ }));

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, undefined),
    );
    expect(screen.getByTestId("location-search").textContent).not.toContain(
      "q=",
    );
  });

  it("sends every active filter as one predicate", async () => {
    renderPage("/tasks?priority=2&area=work&goal=goal-1&due=overdue&q=retro");

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        priority: 2,
        life_area: "work",
        goal_id: "goal-1",
        due_before: TODAY,
        q: "retro",
      }),
    );
  });

  it("renders the shown-of-total result count", async () => {
    vi.mocked(listWeekTasks).mockResolvedValue({
      data: [task()],
      total: 5,
    });
    renderPage();

    expect(await screen.findByText("Showing 1 of 5")).toBeVisible();
  });

  it("falls back to the shown count when the total is unknown", async () => {
    renderPage();

    expect(await screen.findByText("Showing 1")).toBeVisible();
  });
});
