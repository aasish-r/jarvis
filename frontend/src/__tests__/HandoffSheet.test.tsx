import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../ui";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../viewComponents/ViewActionsContext";
import { HandoffSheet } from "../components/HandoffSheet";
import { AppShell } from "../components/AppShell";
import type { BoardCard, BoardZone, WhiteboardRead } from "../types/whiteboard";
import "../viewComponents";

const conversationState = vi.hoisted(() => ({
  messages: [] as {
    id: string;
    role: "user" | "assistant";
    content: string;
    created_at: string;
  }[],
  invokeAction: vi.fn(),
}));

vi.mock("../hooks/useConversation", () => ({
  useConversation: () => ({
    conversation: {
      id: "conversation",
      status: "active",
      messages: conversationState.messages,
    },
    loading: false,
    pendingUser: null,
    streamingText: "",
    thinking: false,
    error: null,
    isStreaming: false,
    liveConfirmations: [],
    panelSet: [],
    idleViews: [
      { component_id: "tasks.whiteboard", title: "Whiteboard", params: {} },
    ],
    send: vi.fn(async () => {}),
    clear: vi.fn(),
    startSessionResolution: vi.fn(),
    approvePending: vi.fn(),
    rejectPending: vi.fn(),
    undoAction: vi.fn(),
    invokeAction: conversationState.invokeAction,
  }),
}));

const boardState = vi.hoisted(() => ({ board: null as WhiteboardRead | null }));

vi.mock("../hooks/useWhiteboard", () => ({
  useWhiteboard: () => ({ board: boardState.board, loading: false }),
}));

const coachApi = vi.hoisted(() => ({
  observeBoardCoach: vi.fn(async () => ({
    observation: null,
    ambient_line: null,
    suggestions: [],
    learning_card: null,
    more: false,
  })),
  dismissBoardCoach: vi.fn(async () => ({ ok: true })),
}));

vi.mock("../api/coaching", () => coachApi);

vi.mock("../components/BellDropdown", () => ({
  BellDropdown: () => <div data-testid="bell" />,
}));

vi.mock("../components/TopNav", () => ({
  TopNav: ({ onToggleRail }: { onToggleRail: () => void }) => (
    <header data-testid="topnav">
      <button onClick={onToggleRail}>Jarvis</button>
    </header>
  ),
}));

function mockViewport(isMobile: boolean) {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: isMobile,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

function card(overrides: Partial<BoardCard>): BoardCard {
  return {
    task_id: "t1",
    reference: "T-1001",
    title: "Untitled card",
    zone: "today",
    life_area: "work",
    estimated_minutes: null,
    scheduled_date: null,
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

function read(zones: Partial<Record<BoardZone, BoardCard[]>>): WhiteboardRead {
  const complete = {
    today: [],
    this_week: [],
    someday: [],
    crossed_off: [],
    ...zones,
  };
  return {
    date: "2026-10-23",
    order_mode: "mine",
    zones: complete,
    counts: {
      today: complete.today.length,
      this_week: complete.this_week.length,
      someday: complete.someday.length,
      crossed_off: complete.crossed_off.length,
    },
    coach_order: null,
  };
}

const DAY_PLAN_VIEW = {
  component_id: "planner.dayPlan",
  title: "Your day plan",
  params: {
    date: "2026-10-23",
    proposal: { blocks: [], skipped_tasks: [], plan_summary: "" },
    task_titles: {},
  },
};

function viewActions(
  invokeAction = vi.fn(async () => ({
    status: "executed",
    views: [DAY_PLAN_VIEW],
  })),
): ViewActions {
  return {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  };
}

function renderSheet({
  request = { date: "2026-10-23", taskIds: ["task-1", "task-2"] },
  onCancel = vi.fn(),
  onConfirm = vi.fn(),
  actions = viewActions(),
}: {
  request?: { date: string; taskIds: string[] };
  onCancel?: () => void;
  onConfirm?: () => void;
  actions?: ViewActions;
} = {}) {
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <ToastProvider>
        <ViewActionsProvider value={actions}>
          <HandoffSheet
            request={request}
            onCancel={onCancel}
            onConfirm={onConfirm}
          />
        </ViewActionsProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
  return { actions, onCancel, onConfirm };
}

async function press(element: HTMLElement) {
  await act(async () => {
    fireEvent.click(element);
  });
}

describe("HandoffSheet", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("asks the planner for TODAY's cards in manual order", async () => {
    const { actions, onConfirm } = renderSheet();

    expect(
      await screen.findByText("Nothing is booked until you confirm."),
    ).toBeInTheDocument();
    expect(actions.invokeAction).toHaveBeenCalledTimes(1);
    expect(actions.invokeAction).toHaveBeenCalledWith(
      "tasks.whiteboard",
      "plan_day",
      { date: "2026-10-23", task_ids: ["task-1", "task-2"] },
    );
    expect(
      await screen.findByText(/couldn't find anything to schedule/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/that didn't/i)).not.toBeInTheDocument();

    await press(screen.getByRole("button", { name: "Open in Planner" }));
    expect(onConfirm).toHaveBeenCalled();
  });

  it("cancels without writing anything", async () => {
    const { actions, onCancel } = renderSheet();
    await waitFor(() => expect(actions.invokeAction).toHaveBeenCalledTimes(1));

    await press(screen.getByRole("button", { name: "Not now" }));

    expect(onCancel).toHaveBeenCalled();
    expect(actions.invokeAction).toHaveBeenCalledTimes(1);
    // The only call is the plan_day read; no board or slot write follows.
    expect(actions.invokeAction).not.toHaveBeenCalledWith(
      "tasks.whiteboard",
      "board_update",
      expect.anything(),
    );
  });

  it("round-trips a tradeoff question with one answer field", async () => {
    const invokeAction = vi
      .fn()
      .mockResolvedValueOnce({
        status: "executed",
        output: {
          date: "2026-10-23",
          question: { id: "q1", prompt: "Which do you protect today?" },
        },
      })
      .mockResolvedValueOnce({
        status: "executed",
        views: [DAY_PLAN_VIEW],
      });
    renderSheet({ actions: viewActions(invokeAction) });

    expect(
      await screen.findByText("Which do you protect today?"),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Your answer"), {
      target: { value: "The writing block" },
    });
    await press(screen.getByRole("button", { name: "Continue" }));

    await waitFor(() => expect(invokeAction).toHaveBeenCalledTimes(2));
    expect(invokeAction).toHaveBeenNthCalledWith(
      2,
      "tasks.whiteboard",
      "plan_day",
      {
        date: "2026-10-23",
        task_ids: ["task-1", "task-2"],
        planning_answer: "The writing block",
      },
    );
    expect(
      await screen.findByText(/couldn't find anything to schedule/i),
    ).toBeInTheDocument();
  });
});

function LocationProbe() {
  const location = useLocation();
  return <span data-testid="loc">{location.pathname}</span>;
}

function shellTree() {
  return (
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <ToastProvider>
        <MemoryRouter initialEntries={["/"]}>
          <Routes>
            <Route
              path="/"
              element={<AppShell userName="Test User" onLogout={vi.fn()} />}
            >
              <Route index element={<div>Home</div>} />
              <Route path="planner" element={<div>Planner page</div>} />
            </Route>
          </Routes>
          <LocationProbe />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}

function renderShell() {
  return render(shellTree());
}

describe("canvas focus and the handoff sheet", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockViewport(false);
    conversationState.messages = [];
    conversationState.invokeAction.mockResolvedValue({
      status: "executed",
      views: [DAY_PLAN_VIEW],
    });
    boardState.board = read({
      today: [
        card({
          task_id: "task-1",
          reference: "T-1043",
          title: "Write the spec",
        }),
        card({ task_id: "task-2", reference: "T-1044", title: "Review diff" }),
      ],
    });
  });

  it("narrows the Conversation on the board and expands the board on demand", async () => {
    renderShell();

    const column = screen.getByTestId("conversation-column");
    expect(column.className).toContain("md:w-[min(36%,380px)]");
    expect(screen.getByTestId("main-panel")).toHaveAttribute(
      "data-conversation",
      "open",
    );

    await press(screen.getByRole("button", { name: "Expand board" }));

    expect(screen.getByTestId("main-panel")).toHaveAttribute(
      "data-conversation",
      "collapsed",
    );
    expect(
      screen.getByRole("button", { name: "Expand Jarvis conversation" }),
    ).toBeInTheDocument();
  });

  it("shows an unread dot for a new assistant message and clears it on expand", async () => {
    const view = renderShell();
    await press(screen.getByRole("button", { name: "Expand board" }));

    conversationState.messages = [
      {
        id: "m1",
        role: "assistant",
        content: "A new note.",
        created_at: "2026-10-23T10:00:00Z",
      },
    ];
    view.rerender(shellTree());

    expect(await screen.findByTestId("rail-unread-dot")).toBeInTheDocument();

    await press(
      screen.getByRole("button", { name: "Expand Jarvis conversation" }),
    );
    expect(screen.queryByTestId("rail-unread-dot")).not.toBeInTheDocument();
    expect(screen.getByTestId("main-panel")).toHaveAttribute(
      "data-conversation",
      "open",
    );
  });

  it("enters focus while the handoff sheet is open and restores on cancel", async () => {
    renderShell();

    await press(
      screen.getByRole("button", { name: "Put today on the calendar" }),
    );

    expect(screen.getByTestId("main-panel")).toHaveAttribute(
      "data-conversation",
      "collapsed",
    );
    expect(
      await screen.findByText("Nothing is booked until you confirm."),
    ).toBeInTheDocument();

    await press(screen.getByRole("button", { name: "Not now" }));

    expect(screen.getByTestId("main-panel")).toHaveAttribute(
      "data-conversation",
      "open",
    );
    expect(
      screen.queryByText("Nothing is booked until you confirm."),
    ).not.toBeInTheDocument();
  });

  it("opens the Planner workspace on confirm", async () => {
    renderShell();

    await press(
      screen.getByRole("button", { name: "Put today on the calendar" }),
    );
    await screen.findByText(/couldn't find anything to schedule/i);
    await press(screen.getByRole("button", { name: "Open in Planner" }));

    expect(await screen.findByText("Planner page")).toBeInTheDocument();
    expect(screen.getByTestId("loc")).toHaveTextContent("/planner");
  });
});
