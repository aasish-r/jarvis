import { todayLocalIso } from "../../lib/dates";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Home } from "../../pages/Home";
import { ConfirmProvider, ToastProvider } from "../../ui";
import type { BoardCard, WhiteboardRead } from "../../types/whiteboard";
import type { UserSettings } from "../../types/settings";
import { ViewActionsProvider } from "../../viewComponents/ViewActionsContext";
import "../../viewComponents";

const api = vi.hoisted(() => ({
  skipTask: vi.fn(async () => ({})),
  deleteTask: vi.fn(async () => {}),
  restoreTask: vi.fn(async () => ({})),
  listOpenTasks: vi.fn(async () => ({ data: [], total: 0 })),
  updateSettings: vi.fn(),
}));

vi.mock("../../api/tasks", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api/tasks")>()),
  skipTask: api.skipTask,
  deleteTask: api.deleteTask,
  restoreTask: api.restoreTask,
  listOpenTasks: api.listOpenTasks,
}));
vi.mock("../../api/settings", () => ({
  getSettings: vi.fn(),
  updateSettings: api.updateSettings,
}));

const state = vi.hoisted(() => ({
  board: null as WhiteboardRead | null,
  settings: null as UserSettings | null,
  bills: [] as unknown[],
  dayPlan: null as unknown,
  coachLine: null as string | null,
}));

vi.mock("../../hooks/useWhiteboard", () => ({
  useWhiteboard: () => ({ board: state.board, loading: false }),
}));
vi.mock("../../hooks/useSettings", () => ({
  useSettings: () => ({ settings: state.settings, loading: false }),
}));
vi.mock("../../hooks/useFinance", () => ({
  useFinanceBills: () => ({ data: state.bills }),
}));
vi.mock("../../hooks/useDayPlan", () => ({
  useDayPlan: () => ({ dayPlan: state.dayPlan }),
}));
vi.mock("../../hooks/useBoardCoach", () => ({
  useBoardCoach: () => ({
    ambientLine: state.coachLine,
    suggestions: [],
    acceptSuggestion: vi.fn(),
    discussSuggestion: vi.fn(),
    refresh: vi.fn(),
  }),
}));
vi.mock("../../viewComponents/ViewComponentHost", () => ({
  ViewComponentHost: ({ componentId }: { componentId: string }) => (
    <div data-testid={`view-${componentId}`} />
  ),
}));
vi.mock("../../components/BacklogDrawer", () => ({
  BacklogDrawer: () => <div data-testid="backlog-drawer" />,
}));
vi.mock("../../components/BoardTaskDetailModal", () => ({
  BoardTaskDetailModal: ({ taskId }: { taskId: string }) => (
    <div data-testid="task-detail">{taskId}</div>
  ),
}));

function card(overrides: Partial<BoardCard>): BoardCard {
  return {
    task_id: "t1",
    status: "scheduled",
    reference: "T-1",
    title: "Untitled",
    zone: "today",
    created_at: "2026-10-20T08:00:00Z",
    life_area: "work",
    estimated_minutes: null,
    scheduled_date: "2026-10-23",
    scheduled_time: null,
    due_date: null,
    completed_at: null,
    deferred_count: 0,
    carried_days: 0,
    board_rank: null,
    note_color: null,
    added_by: "user",
    ...overrides,
  };
}

function board(zones: Partial<WhiteboardRead["zones"]>): WhiteboardRead {
  const full = {
    today: [],
    this_week: [],
    someday: [],
    crossed_off: [],
    ...zones,
  };
  return {
    date: "2026-10-23",
    order_mode: "coach",
    zones: full,
    counts: {
      today: full.today.length,
      this_week: full.this_week.length,
      someday: full.someday.length,
      crossed_off: full.crossed_off.length,
    },
  };
}

function settingsWith(home: UserSettings["surfaces"]["home"]): UserSettings {
  return {
    id: "s",
    push_level: 3,
    show_planner_setup: false,
    coach_sources: {
      journal: true,
      calendar_timetable: true,
      activity_health: false,
      cycle: false,
    },
    coach_methods: {
      anchor_if_then: true,
      smallest_step: true,
      obstacle_contrast: true,
      coping_plan: true,
      fresh_start: true,
    },
    memory_enabled: true,
    surfaces: { home, health: [] },
  };
}

const invokeAction = vi.fn(async () => ({
  status: "executed",
  action_id: "act-1",
}));

function renderHome() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ConfirmProvider>
        <ToastProvider>
          <MemoryRouter>
            <ViewActionsProvider
              value={{
                approvePending: vi.fn(),
                rejectPending: vi.fn(),
                undoAction: vi.fn(async () => {}),
                invokeAction,
              }}
            >
              <Home />
            </ViewActionsProvider>
          </MemoryRouter>
        </ToastProvider>
      </ConfirmProvider>
    </QueryClientProvider>,
  );
}

function openMenu(title: string) {
  fireEvent.click(screen.getByRole("button", { name: `More for ${title}` }));
  return screen.getByRole("menu");
}

describe("Home screen 1: Today", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    state.board = board({
      today: [
        card({ task_id: "a", title: "First", board_rank: 1000 }),
        card({
          task_id: "b",
          title: "Second",
          board_rank: 2000,
          estimated_minutes: 120,
          carried_days: 1,
        }),
        card({
          task_id: "c",
          title: "Third",
          board_rank: 3000,
          status: "in_progress",
        }),
        card({
          task_id: "s",
          title: "Dropped",
          board_rank: 4000,
          status: "skipped",
        }),
      ],
      crossed_off: [
        card({
          task_id: "d",
          title: "Finished",
          zone: "crossed_off",
          status: "done",
          board_rank: 1500,
          completed_at: "2026-10-23T05:30:00Z",
        }),
      ],
      someday: [card({ task_id: "z", title: "Parked", zone: "someday" })],
    });
    state.settings = settingsWith([]);
    state.bills = [];
    state.dayPlan = null;
    state.coachLine = null;
  });
  afterEach(cleanup);

  it("heads the list with the weekday and date and shows no other zones", () => {
    renderHome();

    expect(
      screen.getByRole("heading", { name: "Today · Friday 23 October" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/this week/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/someday/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/crossed off/i)).not.toBeInTheDocument();
    expect(screen.queryByText("Parked")).not.toBeInTheDocument();
  });

  it("keeps a crossed-off row in its place with a strike, and reopens it", () => {
    renderHome();

    const rows = screen.getAllByTestId("task-row");
    expect(
      rows.map(
        (row) =>
          within(row).getByText(/^(First|Second|Third|Finished|Dropped)$/)
            .textContent,
      ),
    ).toEqual(["First", "Finished", "Second", "Third", "Dropped"]);
    const finished = rows[1];
    expect(finished).toHaveAttribute("data-state", "done");
    expect(within(finished).getByTestId("task-strike")).toBeInTheDocument();

    fireEvent.click(
      within(finished).getByRole("button", { name: "Mark Finished not done" }),
    );
    expect(invokeAction).toHaveBeenCalledWith(
      "tasks.whiteboard",
      "board_update",
      { task_id: "d", gesture: "restore" },
    );
  });

  it("completes a task through the board's complete action", () => {
    renderHome();

    fireEvent.click(screen.getByRole("button", { name: "Complete First" }));

    expect(invokeAction).toHaveBeenCalledWith("tasks.whiteboard", "complete", {
      task_id: "a",
    });
  });

  it("offers the five actions in the menu and no separate Skip button", () => {
    renderHome();

    const menu = openMenu("First");

    expect(
      within(menu)
        .getAllByRole("menuitem")
        .map((item) => item.textContent),
    ).toEqual(["Open details", "Skip", "Move earlier", "Move later", "Delete"]);
    expect(
      screen.queryByRole("button", { name: /^skip/i }),
    ).not.toBeInTheDocument();
  });

  it("skips from the menu and Undo restores", async () => {
    renderHome();

    fireEvent.click(within(openMenu("First")).getByText("Skip"));

    await waitFor(() => expect(api.skipTask).toHaveBeenCalledWith("a"));
    const row = screen
      .getAllByTestId("task-row")
      .find((item) => within(item).queryByText("First"))!;
    await waitFor(() => expect(row).toHaveAttribute("data-state", "skipped"));
    expect(within(row).getByText(/Skipped/)).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() => expect(api.restoreTask).toHaveBeenCalledWith("a"));
  });

  it("shows a skipped row dimmed with Restore in its menu", async () => {
    renderHome();

    const row = screen
      .getAllByTestId("task-row")
      .find((item) => within(item).queryByText("Dropped"));
    expect(row).toHaveAttribute("data-state", "skipped");
    expect(within(row!).getByText(/Skipped/)).toBeInTheDocument();

    fireEvent.click(within(openMenu("Dropped")).getByText("Restore"));
    await waitFor(() => expect(api.restoreTask).toHaveBeenCalledWith("s"));
  });

  it("deletes at once with an Undo toast and no confirmation", async () => {
    renderHome();

    fireEvent.click(within(openMenu("First")).getByText("Delete"));

    await waitFor(() => expect(api.deleteTask).toHaveBeenCalledWith("a"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByText("First")).not.toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() => expect(api.restoreTask).toHaveBeenCalledWith("a"));
  });

  it("moves a row one place in today's order", () => {
    renderHome();

    fireEvent.click(within(openMenu("Second")).getByText("Move later"));
    expect(invokeAction).toHaveBeenLastCalledWith(
      "tasks.whiteboard",
      "board_update",
      expect.objectContaining({
        task_id: "b",
        gesture: "place",
        zone: "today",
        after_task_id: "c",
      }),
    );

    fireEvent.click(within(openMenu("Second")).getByText("Move earlier"));
    expect(invokeAction).toHaveBeenLastCalledWith(
      "tasks.whiteboard",
      "board_update",
      expect.objectContaining({ task_id: "b", before_task_id: "a" }),
    );
  });

  it("says Started on a started task and shows no running-Focus strip", () => {
    renderHome();

    expect(screen.getByText(/Work · Started/)).toBeInTheDocument();
    expect(screen.queryByText(/focusing/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^finish$/i })).toBeNull();
    expect(screen.getByText("2h · carried 1 day")).toBeInTheDocument();
  });

  it("finds open tasks including backlog ones and pulls the highlighted into today", async () => {
    api.listOpenTasks.mockResolvedValue({
      data: [
        { id: "z", title: "Plan Kerala trip", priority: 3 },
        { id: "a", title: "Plan First", priority: 3 },
      ] as never,
      total: 2,
    });
    renderHome();
    const input = screen.getByRole("combobox", { name: "Add or find a task" });

    fireEvent.change(input, { target: { value: "plan" } });

    await screen.findByText("Plan Kerala trip");
    const options = screen.getAllByRole("option");
    // "Plan First" is already on today's list, so only the backlog task shows.
    expect(options[0]).toHaveTextContent("Plan Kerala trip");
    expect(options[options.length - 1]).toHaveTextContent("Create ‘plan’");
    fireEvent.keyDown(input, { key: "Enter" });
    expect(invokeAction).toHaveBeenCalledWith(
      "tasks.whiteboard",
      "board_update",
      { task_id: "z", gesture: "place", zone: "today" },
    );
  });

  it("creates the task when nothing matches", async () => {
    renderHome();
    const input = screen.getByRole("combobox", { name: "Add or find a task" });

    fireEvent.change(input, { target: { value: "Buy stamps" } });
    fireEvent.keyDown(input, { key: "Enter" });

    expect(invokeAction).toHaveBeenCalledWith("tasks.whiteboard", "capture", {
      title: "Buy stamps",
      scheduled_date: "2026-10-23",
    });
  });

  it("creates the task for today even before the board has loaded", () => {
    state.board = undefined as unknown as WhiteboardRead;
    renderHome();
    const input = screen.getByRole("combobox", { name: "Add or find a task" });

    fireEvent.change(input, { target: { value: "Buy stamps" } });
    fireEvent.keyDown(input, { key: "Enter" });

    expect(invokeAction).toHaveBeenCalledWith("tasks.whiteboard", "capture", {
      title: "Buy stamps",
      scheduled_date: todayLocalIso(),
    });
  });

  it("opens the Backlog drawer from Backlog · N", () => {
    renderHome();

    fireEvent.click(screen.getByRole("button", { name: "Backlog · 1" }));

    expect(screen.getByTestId("backlog-drawer")).toBeInTheDocument();
  });

  it("shows the calendar, coach and a due bill, and no card for a bill not due", () => {
    const soon = new Date(Date.now() + 3_600_000).toISOString();
    state.dayPlan = {
      scheduled_blocks: [
        {
          title: "Call home",
          starts_at: soon,
          ends_at: null,
          status: "planned",
        },
      ],
      gcal_events: [],
    };
    state.coachLine = "You carried Second from yesterday.";
    state.bills = [
      {
        id: "b1",
        name: "Rent",
        is_active: true,
        next_due_on: "2026-10-23",
        paid_on: null,
      },
      {
        id: "b2",
        name: "Internet",
        is_active: true,
        next_due_on: "2026-10-28",
        paid_on: null,
      },
    ];
    renderHome();

    const side = screen.getByRole("complementary", { name: "For now" });
    expect(within(side).getByText("Call home")).toBeInTheDocument();
    expect(
      within(side).getByText("You carried Second from yesterday."),
    ).toBeInTheDocument();
    expect(within(side).getByText("Rent")).toBeInTheDocument();
    expect(within(side).queryByText("Internet")).not.toBeInTheDocument();
  });
});

describe("Home screens", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    state.board = board({ today: [card({ title: "First" })] });
    state.bills = [];
    state.dayPlan = {
      scheduled_blocks: [
        {
          title: "Call home",
          starts_at: new Date(Date.now() + 3_600_000).toISOString(),
          ends_at: null,
          status: "planned",
        },
      ],
      gcal_events: [],
    };
    state.coachLine = null;
  });
  afterEach(cleanup);

  it("has no dots with one screen and dots with several", () => {
    state.settings = settingsWith([]);
    const { unmount } = renderHome();
    expect(screen.queryByRole("button", { name: /go to screen/i })).toBeNull();
    unmount();

    state.settings = settingsWith([
      [{ view_id: "fitness.weight_trend", props: {} }],
    ]);
    renderHome();
    expect(
      screen.getAllByRole("button", { name: /go to screen/i }),
    ).toHaveLength(2);
    expect(screen.getByText("Weight trend")).toBeInTheDocument();
    expect(screen.getByTestId("view-fitness.weight_trend")).toBeInTheDocument();
  });

  it("moves between screens with the arrow keys on the focused track", () => {
    state.settings = settingsWith([
      [{ view_id: "fitness.weight_trend", props: {} }],
    ]);
    renderHome();
    const track = screen.getByTestId("home-track");

    track.focus();
    fireEvent.keyDown(track, { key: "ArrowRight" });

    expect(
      screen.getByRole("group", { name: "Screen 2 of 2" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Go to screen 2" }),
    ).toHaveAttribute("aria-current", "true");
  });

  it("removes an added view, saves it, and an empty screen disappears", async () => {
    state.settings = settingsWith([
      [{ view_id: "fitness.weight_trend", props: {} }],
    ]);
    api.updateSettings.mockResolvedValue(settingsWith([]));
    renderHome();

    fireEvent.click(screen.getByRole("button", { name: "Remove from Home" }));

    await waitFor(() =>
      expect(api.updateSettings).toHaveBeenCalledWith({
        surfaces: { home: [] },
      }),
    );
  });

  it("does not repeat the calendar fact on screen 1 once the calendar is added", () => {
    state.settings = settingsWith([
      [{ view_id: "planner.dayCalendar", props: {} }],
    ]);
    renderHome();

    expect(screen.queryByText("Next on the calendar")).not.toBeInTheDocument();
  });
});
