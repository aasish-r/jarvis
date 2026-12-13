import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { ToastProvider } from "../../ui";
import { MemoryRouter, Outlet, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../../hooks/useAuth", () => ({
  useAuth: () => ({
    user: { id: "user-1", name: "Test User" },
    loading: false,
    error: null,
    retry: vi.fn(),
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
    mustChangePassword: false,
    requestPasswordReset: vi.fn(),
    changePassword: vi.fn(),
  }),
}));

vi.mock("../../components/AppShell", () => ({
  AppShell: () => <Outlet />,
}));

vi.mock("../../api/goals", () => ({
  createGoal: vi.fn(),
  listGoals: vi.fn(),
  updateGoal: vi.fn(),
}));

vi.mock("../../api/tasks", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/tasks")>();
  return {
    ...actual,
    parseTask: vi.fn(),
    createTask: vi.fn(),
    updateTaskSeries: vi.fn(),
  };
});

import { listGoals } from "../../api/goals";
import { createTask, parseTask, updateTaskSeries } from "../../api/tasks";
import App from "../../App";
import { Goals } from "../../pages/Goals";
import type { GoalCommitment, GoalResponse } from "../../types/goals";
import type { ParsedTaskResponse, TaskResponse } from "../../types/tasks";

/** The REST list's additive commitments field (#263). */
type GoalWithCommitments = GoalResponse & { commitments?: GoalCommitment[] };

function makeGoal(
  overrides: Partial<GoalWithCommitments>,
): GoalWithCommitments {
  return {
    id: "g1",
    name: "Parent goal",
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

function Where() {
  const location = useLocation();
  return <p data-testid="where">{location.pathname + location.search}</p>;
}

function renderAt(url = "/goals") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={[url]}>
          <Where />
          <Goals />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

function stubNarrowWindow() {
  vi.stubGlobal(
    "matchMedia",
    (query: string) =>
      ({
        matches: false,
        media: query,
        addEventListener: () => {},
        removeEventListener: () => {},
      }) as unknown as MediaQueryList,
  );
}

describe("Goals Workspace", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows the list left and the first active goal on the right with its sections (AC1)", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g-off", name: "Paused goal", status: "inactive" }),
      makeGoal({ id: "g-parent", name: "Parent goal", why: "Because" }),
    ]);

    renderAt();

    const list = await screen.findByTestId("goal-workspace-list");
    expect(list).toHaveTextContent("Parent goal");
    expect(list).toHaveTextContent("Paused goal");
    expect(screen.getByTestId("goals-workspace")).toHaveAttribute(
      "data-layout",
      "columns",
    );
    const detail = screen.getByTestId("goal-workspace-detail");
    expect(detail).toHaveTextContent("Parent goal");
    expect(detail).not.toHaveTextContent("Paused goal");
    expect(within(detail).getByText("Habits")).toBeInTheDocument();
    expect(within(detail).getByText("History")).toBeInTheDocument();
    expect(within(detail).getByText("Progress notes")).toBeInTheDocument();
    expect(screen.getByTestId("goal-row-g-parent")).toHaveAttribute(
      "aria-current",
      "true",
    );
  });

  it("nests sub-goals under their parent in the list", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g-parent", name: "Parent goal" }),
      makeGoal({
        id: "g-child",
        name: "Child goal",
        parent_goal_id: "g-parent",
      }),
    ]);

    renderAt();

    const children = await screen.findByTestId("goal-children-g-parent");
    expect(children).toHaveTextContent("Child goal");
  });

  it("selects a sub-goal without leaving the page and links back to its parent (AC2)", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g-parent", name: "Parent goal" }),
      makeGoal({
        id: "g-child",
        name: "Child goal",
        why: "Small steps",
        parent_goal_id: "g-parent",
      }),
    ]);

    renderAt();

    fireEvent.click(await screen.findByTestId("goal-row-g-child"));

    expect(screen.getByTestId("where")).toHaveTextContent(
      "/goals?goal=g-child",
    );
    const detail = screen.getByTestId("goal-workspace-detail");
    expect(detail).toHaveTextContent("Child goal");
    expect(detail).toHaveTextContent("Small steps");

    fireEvent.click(screen.getByTestId("goal-parent-link"));
    expect(screen.getByTestId("where")).toHaveTextContent(
      "/goals?goal=g-parent",
    );
    expect(screen.queryByTestId("goal-parent-link")).not.toBeInTheDocument();
  });

  it("honours ?goal=<id> for any goal, including an inactive sub-goal", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g-parent", name: "Parent goal" }),
      makeGoal({
        id: "g-child",
        name: "Quiet child",
        status: "inactive",
        parent_goal_id: "g-parent",
      }),
    ]);

    renderAt("/goals?goal=g-child");

    const detail = await screen.findByTestId("goal-workspace-detail");
    expect(detail).toHaveTextContent("Quiet child");
    expect(screen.getByTestId("goal-parent-link")).toHaveTextContent(
      "‹ Parent goal",
    );
  });

  it("falls back to the default goal for an unknown ?goal id", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g-parent", name: "Parent goal" }),
    ]);

    renderAt("/goals?goal=nope");

    expect(
      await screen.findByTestId("goal-workspace-detail"),
    ).toHaveTextContent("Parent goal");
  });

  it("rolls sub-goal habits into a parent, grouped by sub-goal name (AC3)", async () => {
    const base = {
      cadence: "Daily",
      since: "2026-10-01",
      stopped_at: null,
      planned_this_week: 7,
      done_this_week: 1,
      left_this_week: 6,
      states: [],
    };
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({
        id: "g-parent",
        name: "Parent goal",
        commitments: [
          {
            ...base,
            series_id: "s-own",
            goal_id: "g-parent",
            title: "Own habit",
          },
        ],
      }),
      makeGoal({
        id: "g-child",
        name: "Child goal",
        parent_goal_id: "g-parent",
        commitments: [
          {
            ...base,
            series_id: "s-sub",
            goal_id: "g-child",
            title: "Sub habit",
          },
        ],
      }),
    ]);

    renderAt();

    expect(
      await screen.findByTestId("commitment-row-s-own"),
    ).toBeInTheDocument();
    const group = screen.getByTestId("habit-group-g-child");
    expect(group).toHaveTextContent("Child goal");
    expect(
      within(group).getByTestId("commitment-row-s-sub"),
    ).toBeInTheDocument();
    // The parent's own habit carries no sub-goal heading.
    expect(screen.getByTestId("habit-group-g-parent")).not.toHaveTextContent(
      "Parent goal",
    );
  });

  it("stacks the list above the goal on a narrow window (AC11)", async () => {
    stubNarrowWindow();
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g-parent", name: "Parent goal" }),
    ]);

    renderAt();

    const workspace = await screen.findByTestId("goals-workspace");
    expect(workspace).toHaveAttribute("data-layout", "stacked");
    const [first, second] = Array.from(workspace.children);
    expect(first).toContainElement(screen.getByTestId("goal-workspace-list"));
    expect(second).toContainElement(
      screen.getByTestId("goal-workspace-detail"),
    );
  });

  it("opens the create form from + New goal", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g-parent", name: "Parent goal" }),
    ]);

    renderAt();

    fireEvent.click(await screen.findByRole("button", { name: "+ New goal" }));

    expect(
      screen.getByPlaceholderText("What are you working toward?"),
    ).toBeInTheDocument();
  });

  it("opens the heavy edit form for the selected goal", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g1", name: "Parent goal" }),
    ]);

    renderAt();

    fireEvent.click(await screen.findByTestId("goal-action-edit-g1"));

    expect(await screen.findByDisplayValue("Parent goal")).toBeInTheDocument();
  });
});

describe("Progress route", () => {
  it("lands an old /progress link on /goals (AC7)", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g1", name: "Parent goal" }),
    ]);
    window.history.pushState({}, "", "/progress");

    render(<App />);

    expect(
      await screen.findByTestId("goal-workspace-list"),
    ).toBeInTheDocument();
    expect(window.location.pathname).toBe("/goals");
  });
});

describe("Goals habit edit and stop", () => {
  function renderPage() {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    return render(
      <QueryClientProvider client={client}>
        <ToastProvider>
          <MemoryRouter>
            <Goals />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>,
    );
  }

  function habit(overrides: Partial<GoalCommitment> = {}): GoalCommitment {
    return {
      series_id: "s1",
      goal_id: "g1",
      title: "Meditate",
      cadence: "Daily",
      cadence_kind: "date_set",
      period: "week",
      since: "2026-10-01",
      stopped_at: null,
      planned_this_week: 7,
      done_this_week: 2,
      left_this_week: 5,
      states: [],
      repeat: {
        cadence: "date_set",
        period: null,
        target_count: null,
        freq: "daily",
        interval: 1,
        weekdays: [],
        month_day: null,
        until: null,
        count: null,
        start_date: "2026-10-01",
      },
      ...overrides,
    };
  }

  it("edits a habit through the series route without needing an occurrence", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g1", name: "Be present", commitments: [habit()] }),
    ]);
    vi.mocked(updateTaskSeries).mockResolvedValue({
      series_id: "s1",
      repeat: null,
      repeat_label: "3 times a week",
      period_start: null,
      period_end: null,
      target_count: 3,
    });

    renderPage();

    fireEvent.click(await screen.findByTestId("habit-edit-s1"));
    expect(screen.getByText("Edit habit · Meditate")).toBeInTheDocument();
    // The series rule pre-fills the one repeat editor.
    expect(screen.getByRole("button", { name: "Daily" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    // Switch the date-set habit to a monthly quota and save.
    fireEvent.click(
      screen.getByRole("button", { name: "N times a week/month" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Month" }));
    fireEvent.click(screen.getByRole("button", { name: "Save repeat" }));

    await waitFor(() => expect(updateTaskSeries).toHaveBeenCalled());
    expect(vi.mocked(updateTaskSeries).mock.calls[0][0]).toBe("s1");
    expect(vi.mocked(updateTaskSeries).mock.calls[0][1]).toMatchObject({
      cadence: "quota",
      period: "month",
      target_count: 3,
    });
  });

  it("stops a habit from its Goals row on any day", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g1", name: "Be present", commitments: [habit()] }),
    ]);
    vi.mocked(updateTaskSeries).mockResolvedValue({
      series_id: "s1",
      repeat: null,
      repeat_label: null,
      period_start: null,
      period_end: null,
      target_count: null,
    });

    renderPage();

    fireEvent.click(await screen.findByTestId("habit-stop-s1"));

    await waitFor(() =>
      expect(updateTaskSeries).toHaveBeenCalledWith("s1", null),
    );
  });

  it("hides the affordances on a stopped habit row", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({
        id: "g1",
        name: "Be present",
        commitments: [habit({ stopped_at: "2026-10-02", repeat: null })],
      }),
    ]);

    renderPage();

    await screen.findByTestId("goal-workspace-detail");
    expect(screen.queryByTestId("habit-edit-s1")).not.toBeInTheDocument();
    expect(screen.queryByTestId("habit-stop-s1")).not.toBeInTheDocument();
  });
});

describe("Goals commitments", () => {
  function renderPage() {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    return render(
      <QueryClientProvider client={client}>
        <ToastProvider>
          <MemoryRouter>
            <Goals />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>,
    );
  }

  function makeParsed(
    overrides: Partial<ParsedTaskResponse> = {},
  ): ParsedTaskResponse {
    return {
      title: "Workout",
      description: null,
      priority: 3,
      due_date: null,
      scheduled_date: null,
      scheduled_time: null,
      estimated_minutes: null,
      effort_level: null,
      effort_category: null,
      goal_id: null,
      ai_reasoning: null,
      ...overrides,
    };
  }

  it("opens the habit sheet prefilled from a goal and refreshes on create", async () => {
    vi.mocked(listGoals).mockResolvedValue([
      makeGoal({ id: "g1", name: "Run a marathon" }),
    ]);
    vi.mocked(parseTask).mockResolvedValue(makeParsed());
    vi.mocked(createTask).mockResolvedValue({
      id: "t1",
      title: "Workout",
    } as TaskResponse);

    renderPage();

    fireEvent.click(await screen.findByTestId("goal-add-commitment-g1"));
    expect(screen.getByText("New habit")).toBeInTheDocument();
    expect(screen.getByTestId("habit-goal")).toHaveTextContent(
      "Run a marathon",
    );
    // Habit-shaped defaults: the repeat is armed and the goal is fixed.
    expect(
      screen.getByRole("button", { name: /How often/i }),
    ).toHaveTextContent("3 times a week");
    expect(screen.queryByLabelText(/select goal/i)).not.toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Workout" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() =>
      expect(screen.getByText("Workout")).toBeInTheDocument(),
    );

    const goalReadsBeforeCreate = vi.mocked(listGoals).mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Create habit" }));

    await waitFor(() => expect(createTask).toHaveBeenCalled());
    expect(vi.mocked(createTask).mock.calls[0][0]).toMatchObject({
      title: "Workout",
      goal_id: "g1",
      repeat: { cadence: "quota", period: "week", target_count: 3 },
    });
    await waitFor(() =>
      expect(vi.mocked(listGoals).mock.calls.length).toBe(
        goalReadsBeforeCreate + 1,
      ),
    );
    await waitFor(() =>
      expect(
        screen.queryByPlaceholderText(/Type naturally/i),
      ).not.toBeInTheDocument(),
    );
  });
});
