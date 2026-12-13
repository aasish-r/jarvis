import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { formatLocalDate, getMonday } from "../../lib/dates";
import type { GoalResponse } from "../../types/goals";
import type { QuotaCard, TaskResponse } from "../../types/tasks";

vi.mock("../../api/tasks", () => ({
  listBoardTasks: vi.fn(),
  listWeekTasks: vi.fn(),
  listQuotas: vi.fn(),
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
import { listBoardTasks, listQuotas, listWeekTasks } from "../../api/tasks";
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

function quotaCard(overrides: Partial<QuotaCard> = {}): QuotaCard {
  return {
    series_id: "series-quota",
    title: "Work out",
    goal_id: null,
    period: "week",
    period_start: WEEK_START,
    period_end: isoAddDays(WEEK_START, 7),
    target_count: 3,
    done_count: 1,
    remaining: 2,
    met: false,
    cadence_label: "3 times a week",
    progress_label: "1 of 3 this week · 2 left",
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
    vi.mocked(listQuotas).mockResolvedValue([]);
  });

  it("shows the week's quota lines above the columns", async () => {
    vi.mocked(listQuotas).mockResolvedValue([
      quotaCard(),
      quotaCard({
        series_id: "series-read",
        title: "Read",
        done_count: 3,
        remaining: 0,
        met: true,
        progress_label: "3 of 3 this week",
      }),
    ]);
    renderPage();

    const summary = await screen.findByTestId("week-quota-summary");
    expect(within(summary).getByText("Work out")).toBeInTheDocument();
    expect(summary).toHaveTextContent("Work out · 1 of 3 this week · 2 left");
    expect(summary).toHaveTextContent("Read · 3 of 3 this week");
    expect(listQuotas).toHaveBeenCalledWith(WEEK_START);
  });

  it("defaults to the Week with its filters and no search bar", async () => {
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
    expect(screen.queryByLabelText("Search tasks")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Due" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Scheduled" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Clear all" })).toBeVisible();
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

  it("writes a due range preset into the URL params and the read", async () => {
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.click(screen.getByRole("button", { name: "Due" }));
    fireEvent.click(screen.getByRole("button", { name: "Overdue" }));

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        due_before: TODAY,
      }),
    );
    const location = screen.getByTestId("location-search").textContent ?? "";
    expect(location).toContain(`due_before=${TODAY}`);
    expect(
      screen.getByRole("button", { name: /Remove Due before/ }),
    ).toBeVisible();
  });

  it("maps the due-today preset to a one-day window", async () => {
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.click(screen.getByRole("button", { name: "Due" }));
    fireEvent.click(screen.getByRole("button", { name: "Due today" }));

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        due_after: TODAY,
        due_before: isoAddDays(TODAY, 1),
      }),
    );
  });

  it("keeps Unscheduled under Scheduled, not Due", async () => {
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.click(screen.getByRole("button", { name: "Scheduled" }));
    fireEvent.click(screen.getByRole("button", { name: "Unscheduled" }));

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        unscheduled: true,
      }),
    );
    const location = screen.getByTestId("location-search").textContent ?? "";
    expect(location).toContain("unscheduled=true");
    expect(
      screen.getByRole("button", { name: "Remove Unscheduled" }),
    ).toBeVisible();
  });

  it("clears a due window from the summary", async () => {
    renderPage("/tasks?due_before=2026-10-01");

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenCalledWith(WEEK_START, {
        due_before: "2026-10-01",
      }),
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Remove Due before Oct 1" }),
    );

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, undefined),
    );
    expect(screen.getByTestId("location-search").textContent).not.toContain(
      "due_before",
    );
  });

  it("writes a scheduled range preset into the URL params and the read", async () => {
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.click(screen.getByRole("button", { name: "Scheduled" }));
    fireEvent.click(screen.getByRole("button", { name: "Today" }));

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        scheduled_after: TODAY,
        scheduled_before: isoAddDays(TODAY, 1),
      }),
    );
    const location = screen.getByTestId("location-search").textContent ?? "";
    expect(location).toContain(`scheduled_after=${TODAY}`);
    expect(location).toContain(`scheduled_before=${isoAddDays(TODAY, 1)}`);
    expect(
      screen.getByRole("button", { name: /Remove Scheduled/ }),
    ).toBeVisible();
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
    renderPage(
      `/tasks?priority=2&area=work&goal=goal-1&due_before=${TODAY}&q=retro`,
    );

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

  it("uses the Week's own pool for the total, not the Board's", async () => {
    vi.mocked(listWeekTasks).mockResolvedValue({
      data: [task()],
      total: 20,
    });
    vi.mocked(listBoardTasks).mockResolvedValue({
      data: board,
      total: 43,
    });
    renderPage();

    expect(await screen.findByText("Showing 1 of 20")).toBeVisible();
    expect(screen.queryByText("Showing 1 of 43")).not.toBeInTheDocument();
  });

  it("falls back to the shown count when the total is unknown", async () => {
    renderPage();

    expect(await screen.findByText("Showing 1")).toBeVisible();
  });

  it("clears every filter and chip from Clear all", async () => {
    renderPage(
      `/tasks?priority=2&area=work&goal=goal-1&due_before=${TODAY}&q=retro`,
    );
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "Remove Priority: P2" }),
      ).toBeVisible(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Clear all" }));

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, undefined),
    );
    const location = screen.getByTestId("location-search").textContent ?? "";
    expect(location).not.toContain("priority=");
    expect(location).not.toContain("area=");
    expect(location).not.toContain("goal=");
    expect(location).not.toContain("due_before=");
    expect(location).not.toContain("q=");
    expect(
      screen.queryByRole("button", { name: /Remove Priority/ }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Remove Life area/ }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Remove Goal/ }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Remove Due/ }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Remove Search/ }),
    ).not.toBeInTheDocument();
  });
});

describe("Tasks without selection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listGoals).mockResolvedValue([goal()]);
    vi.mocked(listQuotas).mockResolvedValue([]);
    vi.mocked(listBoardTasks).mockResolvedValue({ data: board, total: null });
    vi.mocked(listWeekTasks).mockResolvedValue({
      data: [
        task({ id: "task-1", title: "First task", reference_number: 1 }),
        task({ id: "task-2", title: "Second task", reference_number: 2 }),
      ],
      total: null,
    });
  });

  it("offers no select circle, Select all or bulk bar on the Week", async () => {
    renderPage();
    await screen.findByText("First task");

    expect(
      screen.queryByRole("button", { name: /select/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("toolbar", { name: "Bulk actions" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Search tasks")).not.toBeInTheDocument();
  });

  it("offers no select circle, Select all or search on the Board", async () => {
    vi.mocked(listBoardTasks).mockResolvedValue({
      data: {
        ...board,
        confirmed: [task({ id: "task-3", title: "Board task" })],
      },
      total: null,
    });
    renderPage("/tasks?view=board");
    await screen.findByText("Board task");

    expect(
      screen.queryByRole("button", { name: /select/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Search tasks")).not.toBeInTheDocument();
  });
});
