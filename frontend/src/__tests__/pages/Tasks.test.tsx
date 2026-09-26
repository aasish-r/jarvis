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
import type { TaskResponse } from "../../types/tasks";

vi.mock("../../api/tasks", () => ({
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
import {
  listBoardTasks,
  listWeekTasks,
  parseTaskFilter,
} from "../../api/tasks";
import { Tasks } from "../../pages/Tasks";
import type { ParsedTaskFilter } from "../../types/tasks";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../../viewComponents/ViewActionsContext";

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

/**
 * Render the page on the trust spine so the bulk bar's invoked capability can
 * be observed. The page normally runs inside `ConversationSpineProvider`; this
 * supplies the same `ViewActions` seam with a spy `invokeAction`.
 */
function renderPageWithSpine(
  invokeAction: ViewActions["invokeAction"],
  entry = "/tasks",
) {
  const actions: ViewActions = {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  };
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ViewActionsProvider value={actions}>
        <MemoryRouter initialEntries={[entry]}>
          <Routes>
            <Route path="/tasks" element={<Tasks />} />
          </Routes>
        </MemoryRouter>
      </ViewActionsProvider>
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
    vi.mocked(parseTaskFilter).mockResolvedValue({});
  });

  it("asks Jarvis to turn a sentence into several filters", async () => {
    vi.mocked(parseTaskFilter).mockResolvedValue({
      priority: 1,
      life_area: "work",
      unscheduled: true,
    });
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.change(screen.getByLabelText("Search tasks"), {
      target: { value: "high priority work tasks I haven't scheduled yet" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Ask Jarvis/ }));

    await waitFor(() =>
      expect(parseTaskFilter).toHaveBeenCalledWith(
        "high priority work tasks I haven't scheduled yet",
      ),
    );
    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        priority: 1,
        life_area: "work",
        unscheduled: true,
      }),
    );
    const location = screen.getByTestId("location-search").textContent ?? "";
    expect(location).toContain("priority=1");
    expect(location).toContain("area=work");
    expect(location).toContain("unscheduled=true");
    expect(
      screen.getByRole("button", { name: "Remove Priority: P1" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Remove Life area: Work" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Remove Unscheduled" }),
    ).toBeVisible();
    expect(screen.getByDisplayValue(/high priority work tasks/)).toBeVisible();
  });

  it("keeps a mixed sentence's text and due window as filters", async () => {
    vi.mocked(parseTaskFilter).mockResolvedValue({
      query: "party",
      due_before: "2026-10-01",
    });
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.change(screen.getByLabelText("Search tasks"), {
      target: { value: "tasks about the party due before October" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Ask Jarvis/ }));

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        q: "party",
        due_before: "2026-10-01",
      }),
    );
    const location = screen.getByTestId("location-search").textContent ?? "";
    expect(location).toContain("q=party");
    expect(location).toContain("due_before=2026-10-01");
    expect(
      screen.getByRole("button", { name: "Remove Search: “party”" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Remove Due before Oct 1" }),
    ).toBeVisible();
  });

  it("shows an Understanding… state while the sentence is parsed", async () => {
    let resolveParse!: (value: ParsedTaskFilter) => void;
    vi.mocked(parseTaskFilter).mockReturnValue(
      new Promise((resolve) => {
        resolveParse = resolve;
      }),
    );
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.change(screen.getByLabelText("Search tasks"), {
      target: { value: "work tasks soon" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Ask Jarvis/ }));

    expect(await screen.findByText("Understanding…")).toBeVisible();

    resolveParse({ life_area: "work" });
    await waitFor(() =>
      expect(screen.queryByText("Understanding…")).not.toBeInTheDocument(),
    );
  });

  it("falls back to a plain text search when nothing is interpreted", async () => {
    vi.mocked(parseTaskFilter).mockResolvedValue({});
    renderPage("/tasks?view=board");
    await screen.findByTestId("tasks-board-view");

    fireEvent.change(screen.getByLabelText("Search tasks"), {
      target: { value: "something vague" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Ask Jarvis/ }));

    await waitFor(() =>
      expect(parseTaskFilter).toHaveBeenCalledWith("something vague"),
    );
    await waitFor(() =>
      expect(listBoardTasks).toHaveBeenLastCalledWith({ q: "something vague" }),
    );
    expect(screen.getByTestId("location-search").textContent).toContain("q=");
    expect(
      screen.getByRole("button", { name: "Remove Search: “something vague”" }),
    ).toBeVisible();
  });

  it("treats a removed parsed chip as manual without re-parsing", async () => {
    vi.mocked(parseTaskFilter).mockResolvedValue({
      priority: 2,
      life_area: "work",
      query: "retro",
    });
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.change(screen.getByLabelText("Search tasks"), {
      target: { value: "work retro tasks" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Ask Jarvis/ }));
    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        priority: 2,
        life_area: "work",
        q: "retro",
      }),
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Remove Life area: Work" }),
    );

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        priority: 2,
        q: "retro",
      }),
    );
    expect(parseTaskFilter).toHaveBeenCalledTimes(1);
    expect(
      screen.queryByRole("button", { name: "Remove Life area: Work" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Remove Priority: P2" }),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: /Ask Jarvis/ })).toBeVisible();
    expect(
      screen.queryByRole("button", { name: /Re-ask/ }),
    ).not.toBeInTheDocument();
  });

  it("resets the Ask state when a parsed filter is changed by hand", async () => {
    vi.mocked(parseTaskFilter).mockResolvedValue({ priority: 2 });
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.change(screen.getByLabelText("Search tasks"), {
      target: { value: "P2 tasks" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Ask Jarvis/ }));
    await screen.findByRole("button", { name: "Priority: P2" });
    expect(screen.getByRole("button", { name: /Re-ask/ })).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Priority: P2" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "P3" }));

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Ask Jarvis/ })).toBeVisible(),
    );
    expect(parseTaskFilter).toHaveBeenCalledTimes(1);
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

  it("keeps a parsed scheduled window as filters", async () => {
    vi.mocked(parseTaskFilter).mockResolvedValue({
      scheduled_after: "2026-09-16",
      scheduled_before: "2026-09-17",
    });
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.change(screen.getByLabelText("Search tasks"), {
      target: { value: "tasks scheduled for today" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Ask Jarvis/ }));

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        scheduled_after: "2026-09-16",
        scheduled_before: "2026-09-17",
      }),
    );
    const location = screen.getByTestId("location-search").textContent ?? "";
    expect(location).toContain("scheduled_after=2026-09-16");
    expect(location).toContain("scheduled_before=2026-09-17");
    expect(
      screen.getByRole("button", { name: "Remove Scheduled: Sep 16" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Remove Scheduled before Sep 17" }),
    ).toBeVisible();
  });

  it("keeps a parsed created window as filters", async () => {
    vi.mocked(parseTaskFilter).mockResolvedValue({
      created_after: "2026-09-01",
      created_before: "2026-10-01",
    });
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.change(screen.getByLabelText("Search tasks"), {
      target: { value: "tasks created in September" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Ask Jarvis/ }));

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        created_after: "2026-09-01",
        created_before: "2026-10-01",
      }),
    );
    const location = screen.getByTestId("location-search").textContent ?? "";
    expect(location).toContain("created_after=2026-09-01");
    expect(location).toContain("created_before=2026-10-01");
    expect(
      screen.getByRole("button", { name: "Remove Created: Sep 1" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Remove Created before Oct 1" }),
    ).toBeVisible();
  });

  it("resets the Ask state when a parsed scheduled chip is removed", async () => {
    vi.mocked(parseTaskFilter).mockResolvedValue({
      scheduled_after: "2026-09-16",
      scheduled_before: "2026-09-17",
    });
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.change(screen.getByLabelText("Search tasks"), {
      target: { value: "tasks scheduled for today" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Ask Jarvis/ }));
    await screen.findByRole("button", { name: "Remove Scheduled: Sep 16" });
    expect(screen.getByRole("button", { name: /Re-ask/ })).toBeVisible();

    fireEvent.click(
      screen.getByRole("button", { name: "Remove Scheduled: Sep 16" }),
    );

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        scheduled_before: "2026-09-17",
      }),
    );
    expect(
      screen.queryByRole("button", { name: "Remove Scheduled: Sep 16" }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Ask Jarvis/ })).toBeVisible();
    expect(
      screen.queryByRole("button", { name: /Re-ask/ }),
    ).not.toBeInTheDocument();
    expect(parseTaskFilter).toHaveBeenCalledTimes(1);
  });

  it("sends a scheduled preset to the server and into the URL", async () => {
    renderPage();
    await screen.findByText("Weekly task");

    fireEvent.click(screen.getByRole("button", { name: "Scheduled" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Scheduled: Today" }));

    await waitFor(() =>
      expect(listWeekTasks).toHaveBeenLastCalledWith(WEEK_START, {
        scheduled_after: TODAY,
        scheduled_before: isoAddDays(TODAY, 1),
      }),
    );
    expect(screen.getByTestId("location-search").textContent).toContain(
      "scheduled=today",
    );
    expect(
      screen.getByRole("button", { name: "Remove Scheduled: Today" }),
    ).toBeVisible();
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

describe("Tasks select mode and bulk bar", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(listGoals).mockResolvedValue([goal()]);
    vi.mocked(parseTaskFilter).mockResolvedValue({});
    vi.mocked(listBoardTasks).mockResolvedValue({ data: board, total: null });
  });

  function twoTasks(): TaskResponse[] {
    return [
      task({ id: "task-1", title: "First task", reference_number: 1 }),
      task({ id: "task-2", title: "Second task", reference_number: 2 }),
    ];
  }

  async function selectTwo() {
    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    const boxes = screen.getAllByRole("checkbox");
    expect(boxes).toHaveLength(2);
    fireEvent.click(boxes[0]);
    fireEvent.click(boxes[1]);
  }

  it("reveals a checkbox per card in select mode and counts the selection", async () => {
    vi.mocked(listWeekTasks).mockResolvedValue({
      data: twoTasks(),
      total: null,
    });
    renderPageWithSpine(vi.fn(async () => ({ status: "executed" })));
    await screen.findByText("First task");

    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: "Select" }));

    expect(screen.getAllByRole("checkbox")).toHaveLength(2);
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    expect(screen.getByText("1 selected")).toBeVisible();
    fireEvent.click(screen.getAllByRole("checkbox")[1]);
    expect(screen.getByText("2 selected")).toBeVisible();
  });

  it("bulk-completes the selected tasks through the list capability", async () => {
    vi.mocked(listWeekTasks).mockResolvedValue({
      data: twoTasks(),
      total: null,
    });
    const invokeAction = vi.fn(async () => ({ status: "executed" }));
    renderPageWithSpine(invokeAction);
    await screen.findByText("First task");

    await selectTwo();
    fireEvent.click(screen.getByRole("button", { name: "Complete" }));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("tasks.list", "bulk_complete", {
        ids: ["task-1", "task-2"],
      }),
    );
  });

  it("bulk-sets the priority with set_priority", async () => {
    vi.mocked(listWeekTasks).mockResolvedValue({
      data: twoTasks(),
      total: null,
    });
    const invokeAction = vi.fn(async () => ({ status: "executed" }));
    renderPageWithSpine(invokeAction);
    await screen.findByText("First task");

    await selectTwo();
    const bulkBar = within(
      screen.getByRole("toolbar", { name: "Bulk actions" }),
    );
    fireEvent.click(bulkBar.getByRole("button", { name: "Priority" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "P3" }));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("tasks.list", "bulk_update", {
        ids: ["task-1", "task-2"],
        set_priority: 3,
      }),
    );
  });

  it("bulk-sets the life area with set_life_area", async () => {
    vi.mocked(listWeekTasks).mockResolvedValue({
      data: twoTasks(),
      total: null,
    });
    const invokeAction = vi.fn(async () => ({ status: "executed" }));
    renderPageWithSpine(invokeAction);
    await screen.findByText("First task");

    await selectTwo();
    const bulkBar = within(
      screen.getByRole("toolbar", { name: "Bulk actions" }),
    );
    fireEvent.click(bulkBar.getByRole("button", { name: "Life area" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Personal" }));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("tasks.list", "bulk_update", {
        ids: ["task-1", "task-2"],
        set_life_area: "personal",
      }),
    );
  });

  it("surfaces the pending confirmation for a destructive bulk delete", async () => {
    vi.mocked(listWeekTasks).mockResolvedValue({
      data: twoTasks(),
      total: null,
    });
    const invokeAction = vi.fn(async () => ({
      status: "pending",
      pending_action_id: "p1",
    }));
    renderPageWithSpine(invokeAction);
    await screen.findByText("First task");

    await selectTwo();
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith("tasks.list", "bulk_delete", {
        ids: ["task-1", "task-2"],
      }),
    );
    expect(
      await screen.findByText(/confirm the delete in the panel/i),
    ).toBeVisible();
  });

  it("clearing the selection dismisses the bar and leaves the tasks", async () => {
    vi.mocked(listWeekTasks).mockResolvedValue({
      data: twoTasks(),
      total: null,
    });
    const invokeAction = vi.fn(async () => ({ status: "executed" }));
    renderPageWithSpine(invokeAction);
    await screen.findByText("First task");

    await selectTwo();
    expect(screen.getByText("2 selected")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Clear selection" }));

    expect(screen.queryByText("2 selected")).not.toBeInTheDocument();
    expect(screen.getByText("First task")).toBeVisible();
    expect(screen.getByText("Second task")).toBeVisible();
    expect(invokeAction).not.toHaveBeenCalled();
  });

  it("bulk-completes the board selection through the board capability", async () => {
    vi.mocked(listBoardTasks).mockResolvedValue({
      data: {
        ...board,
        confirmed: [
          task({ id: "b1", title: "Board one", scheduled_date: null }),
          task({ id: "b2", title: "Board two", scheduled_date: null }),
        ],
      },
      total: null,
    });
    const invokeAction = vi.fn(async () => ({ status: "executed" }));
    renderPageWithSpine(invokeAction, "/tasks?view=board");
    await screen.findByText("Board one");

    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    const boxes = screen.getAllByRole("checkbox");
    expect(boxes).toHaveLength(2);
    fireEvent.click(boxes[0]);
    fireEvent.click(boxes[1]);
    fireEvent.click(screen.getByRole("button", { name: "Complete" }));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "tasks.board",
        "bulk_complete",
        {
          ids: ["b1", "b2"],
        },
      ),
    );
  });
});
