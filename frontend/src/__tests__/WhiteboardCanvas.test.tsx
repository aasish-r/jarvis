import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi, type Mock } from "vitest";
import type { InvokeActionResult } from "../types/conversation";
import type { ViewActions } from "../viewComponents/ViewActionsContext";
import {
  ViewActionsProvider,
  useViewActions,
} from "../viewComponents/ViewActionsContext";
import { ViewComponentHost } from "../viewComponents/ViewComponentHost";
import { getViewComponent } from "../viewComponents/registry";
import { ConfirmProvider, ToastProvider } from "../ui";
import { ConversationSpineProvider } from "../components/ConversationSpine";
import { BoardCoachProvider } from "../components/BoardCoachContext";
import type { BoardLearningCard, BoardSuggestion } from "../api/coaching";
import type { BoardCard, BoardZone, WhiteboardRead } from "../types/whiteboard";
import type { QuotaCard } from "../types/tasks";
import "../viewComponents";

/**
 * The board's interactive surface. Actions are invoked through the Conversation
 * trust spine (mocked here) exactly as the Pane host provides them; the card
 * data is stubbed at the read hook so gestures can be asserted by their params.
 */
const state = vi.hoisted(() => ({
  board: null as WhiteboardRead | null,
}));

const coachApi = vi.hoisted(() => ({
  observeBoardCoach: vi.fn(() => new Promise(() => {})),
  dismissBoardCoach: vi.fn(async () => ({ ok: true })),
  rankBoardCoach: vi.fn(async () => ({
    date: "2026-10-23",
    source: "fallback",
    ranking: [],
    generated_at: "2026-10-23T09:00:00Z",
  })),
}));

vi.mock("../api/coaching", () => coachApi);

vi.mock("../hooks/useWhiteboard", () => ({
  useWhiteboard: () => ({ board: state.board, loading: false }),
}));

const convoApi = vi.hoisted(() => ({
  getConversation: vi.fn(async () => ({
    id: "conversation",
    status: "active",
    messages: [],
  })),
  invokeAction: vi.fn(),
  approvePendingAction: vi.fn(),
  rejectPendingAction: vi.fn(),
  clearConversation: vi.fn(),
  seedSessionResolution: vi.fn(),
  streamTurn: vi.fn(),
  undoAction: vi.fn(),
}));

vi.mock("../api/conversation", () => convoApi);

const taskApi = vi.hoisted(() => ({
  getTask: vi.fn(),
  deleteTask: vi.fn<() => Promise<void>>(async () => {}),
  logQuota: vi.fn(async () => ({})),
}));

vi.mock("../api/tasks", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/tasks")>();
  return {
    ...actual,
    getTask: taskApi.getTask,
    deleteTask: taskApi.deleteTask,
    logQuota: taskApi.logQuota,
  };
});

// The detail modal has its own suite; the board only needs to prove it hands
// over the pressed card's id.
vi.mock("../components/BoardTaskDetailModal", () => ({
  BoardTaskDetailModal: ({ taskId }: { taskId: string }) => (
    <div role="dialog" aria-label="Task details">
      {taskId}
    </div>
  ),
}));

// The margin and the learning detail have their own suites. These stubs expose
// the two hand-offs the board must wire: a suggestion opens its task's detail,
// a learning card opens the learning detail.
vi.mock("../components/CoachMargin", () => ({
  CoachMargin: ({
    suggestions,
    learningCard,
    onOpenSuggestionTask,
    onOpenLearning,
  }: {
    suggestions: BoardSuggestion[];
    learningCard: BoardLearningCard | null;
    onOpenSuggestionTask?: (suggestion: BoardSuggestion) => void;
    onOpenLearning?: (card: BoardLearningCard) => void;
  }) => (
    <div>
      {suggestions.map((suggestion) => (
        <button
          key={suggestion.id}
          onClick={() => onOpenSuggestionTask?.(suggestion)}
        >
          open suggestion {suggestion.task_id}
        </button>
      ))}
      {learningCard ? (
        <button onClick={() => onOpenLearning?.(learningCard)}>
          open learning {learningCard.learning_id}
        </button>
      ) : null}
    </div>
  ),
}));

vi.mock("../components/LearningDetailModal", () => ({
  LearningDetailModal: ({
    learningId,
    onClose,
    onChanged,
  }: {
    learningId: string;
    onClose: () => void;
    onChanged?: () => void;
  }) => (
    <div role="dialog" aria-label="Learning details">
      {learningId}
      <button onClick={() => onChanged?.()}>learning write</button>
      <button onClick={onClose}>learning close</button>
    </div>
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

/** Fire a gesture and let the async invoke/toast state flush inside act(). */
async function press(element: HTMLElement) {
  await act(async () => {
    fireEvent.click(element);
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

function read(
  zones: Partial<Record<BoardZone, BoardCard[]>> = {},
  quotas: QuotaCard[] = [],
): WhiteboardRead {
  const complete = {
    today: [],
    this_week: [],
    someday: [],
    crossed_off: [],
    ...zones,
  };
  return {
    date: "2026-10-23",
    order_mode: "coach",
    zones: complete,
    counts: {
      today: complete.today.length,
      this_week: complete.this_week.length,
      someday: complete.someday.length,
      crossed_off: complete.crossed_off.length,
    },
    quotas,
  };
}

/** A derived quota card; it is never a task row, so it has no reference. */
function quota(overrides: Partial<QuotaCard> = {}): QuotaCard {
  return {
    series_id: "series-quota",
    title: "Work out",
    goal_id: null,
    period: "week",
    period_start: "2026-10-19",
    period_end: "2026-10-26",
    target_count: 3,
    done_count: 1,
    remaining: 2,
    met: false,
    cadence_label: "3 times a week",
    progress_label: "1 of 3 this week · 2 left",
    ...overrides,
  };
}

type InvokeBoardAction = (
  componentId: string,
  actionId: string,
  params: Record<string, unknown>,
) => Promise<InvokeActionResult>;

interface BoardMocks {
  invokeAction: Mock<InvokeBoardAction>;
  undoAction: Mock<(actionId: string) => Promise<void>>;
}

/** The mocked observe call's trigger, without widening the shared mock. */
function observeTriggers(trigger: string): number {
  const calls = coachApi.observeBoardCoach.mock.calls as unknown as Array<
    [{ trigger?: string }]
  >;
  return calls.filter(([input]) => input?.trigger === trigger).length;
}

const COACH_SUGGESTION: BoardSuggestion = {
  id: "sug-1",
  title: "Keep 'Review the migration diff' on today",
  reason: "carried 3 days",
  kind: "carried",
  section: "today",
  task_title: "Review the migration diff",
  task_id: "task-9",
};

const COACH_LEARNING: BoardLearningCard = {
  learning_id: "learn-1",
  title: "Mornings are for writing",
  lesson: "Deep work before the first meeting is the pattern that holds.",
  evidence_count: 3,
  source_date: "2026-10-18",
};

function renderBoard({
  invokeAction = vi.fn<InvokeBoardAction>(async () => ({
    status: "executed",
    action_id: "action-1",
  })),
  undoAction = vi.fn<(actionId: string) => Promise<void>>(async () => {}),
  withCoach = false,
}: Partial<BoardMocks> & { withCoach?: boolean } = {}): BoardMocks {
  const actions: ViewActions = {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction,
    invokeAction,
  };
  const board = (
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <ConfirmProvider>
        <ToastProvider>
          <ViewActionsProvider value={actions}>
            <ViewComponentHost componentId="tasks.whiteboard" payload={{}} />
          </ViewActionsProvider>
        </ToastProvider>
      </ConfirmProvider>
    </QueryClientProvider>
  );
  render(
    withCoach ? (
      <BoardCoachProvider onSend={vi.fn(async () => {})}>
        {board}
      </BoardCoachProvider>
    ) : (
      board
    ),
  );
  return { invokeAction, undoAction };
}

function region(name: string) {
  return screen.getByRole("region", { name });
}

/** A dense SOMEDAY list: T-2001… with a matching title per card. */
function somedayCards(count: number): BoardCard[] {
  return Array.from({ length: count }, (_, index) =>
    card({
      task_id: `s${index + 1}`,
      reference: `T-${2001 + index}`,
      title: `Parked card ${index + 1}`,
      zone: "someday",
    }),
  );
}

function somedayRegionCards(): HTMLElement[] {
  // Role, not testid: the pin/tape decorations also start `whiteboard-card-`.
  return within(region("Someday")).queryAllByRole("article");
}

function searchSomeday(value: string) {
  fireEvent.change(screen.getByLabelText("Search Someday cards"), {
    target: { value },
  });
}

/** A dense THIS WEEK list: T-1101… with a matching title per card. */
function thisWeekCards(count: number): BoardCard[] {
  return Array.from({ length: count }, (_, index) =>
    card({
      task_id: `w${index + 1}`,
      reference: `T-${1101 + index}`,
      title: `Week card ${index + 1}`,
      zone: "this_week",
    }),
  );
}

function thisWeekRegionCards(): HTMLElement[] {
  return within(region("This week")).queryAllByRole("article");
}

/** Open the folded row that holds THIS WEEK and SOMEDAY. */
async function expandLaterRow() {
  await press(
    await screen.findByRole("button", { name: /this week & someday/i }),
  );
}

async function openCardMenu(reference: string) {
  await press(
    screen.getByRole("button", { name: `Card actions for ${reference}` }),
  );
}

async function chooseMenuItem(name: string) {
  await press(await screen.findByRole("menuitem", { name }));
}

// --- T4 (#276): a quota's derived card in TODAY with the one log gesture ----

describe("WhiteboardCanvas quota notes", () => {
  beforeEach(() => {
    mockViewport(false);
    state.board = read();
    vi.clearAllMocks();
  });

  it("renders a quota note in TODAY and logs it with the one button", async () => {
    state.board = read({}, [quota()]);
    renderBoard();

    const today = within(region("Today"));
    expect(today.getByText("Work out")).toBeInTheDocument();
    expect(today.getByText("1 of 3 this week · 2 left")).toBeInTheDocument();
    expect(today.getByText("3 times a week")).toBeInTheDocument();
    // A quota is a cadence, not a card: no checkbox, no zone count. A board
    // holding only a quota is not the empty board.
    expect(today.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(
      screen.queryByText(/Nothing on the board yet/),
    ).not.toBeInTheDocument();

    await press(today.getByRole("button", { name: "Log it" }));

    await waitFor(() =>
      expect(taskApi.logQuota).toHaveBeenCalledWith("series-quota"),
    );
  });

  it("renders the quota note in the phone's Today list", () => {
    mockViewport(true);
    state.board = read({}, [
      quota({ title: "Read", progress_label: "2 of 3 this week" }),
    ]);
    renderBoard();

    expect(screen.getByTestId("whiteboard-mobile-list")).toBeInTheDocument();
    const today = within(screen.getByRole("region", { name: "Today" }));
    expect(today.getByText("Read")).toBeInTheDocument();
    expect(today.getByText("2 of 3 this week")).toBeInTheDocument();
    expect(today.getByRole("button", { name: "Log it" })).toBeInTheDocument();
  });
});

describe("WhiteboardCanvas actions", () => {
  beforeEach(() => {
    mockViewport(false);
    state.board = read();
    vi.clearAllMocks();
  });

  it("declares the board's ambient action allowlist", () => {
    const def = getViewComponent("tasks.whiteboard");

    expect(def?.actions?.complete).toEqual({
      capability: "tasks.complete",
      label: "Complete",
    });
    expect(def?.actions?.board_update).toEqual({
      capability: "tasks.board_update",
      label: expect.any(String),
    });
    expect(def?.actions?.capture).toEqual({
      capability: "tasks.create",
      label: expect.any(String),
    });
    // The board→Planner handoff is route context (`usePlannerHandoff`), not a
    // view action; it is deliberately absent from the allowlist.
  });

  it("makes the whole note the press-and-hold drag surface", () => {
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "Write the spec" }),
      ],
    });
    renderBoard();

    // The pointer listener sits on the paper itself, not only the ⠿ handle, so
    // the note can be grabbed anywhere. Its buttons still guard their own
    // presses (covered by the click tests above).
    within(region("Today"))
      .getAllByRole("article")
      .forEach((note) => expect(note).toHaveClass("cursor-grab"));
  });

  it("crosses a card off through the complete action and lands it in Crossed off", async () => {
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "Write the spec" }),
      ],
    });
    const { invokeAction } = renderBoard();

    await press(
      screen.getByRole("button", { name: "Complete Write the spec" }),
    );

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "complete",
        { task_id: "1" },
      ),
    );
    expect(
      within(region("Crossed off")).getByText("Write the spec"),
    ).toBeInTheDocument();
    // dnd-kit also renders a role="status" live region, so assert the toast text.
    expect(screen.getByText("Crossed off.")).toBeInTheDocument();
  });

  it("offers Undo on the toast and undoes the action id", async () => {
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "Write the spec" }),
      ],
    });
    const { undoAction } = renderBoard();

    await press(
      screen.getByRole("button", { name: "Complete Write the spec" }),
    );
    await press(await screen.findByRole("button", { name: "Undo" }));

    await waitFor(() => expect(undoAction).toHaveBeenCalledWith("action-1"));
  });

  it("gives the card menu a readable panel width, not the 24px anchor", async () => {
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "Write the spec" }),
      ],
    });
    renderBoard();

    await openCardMenu("T-1043");

    const menu = await screen.findByRole("menu");
    expect(menu).toHaveStyle({ width: "190px" });
    // The actions are inside that panel, not overflowing it.
    expect(
      within(menu).getByRole("menuitem", { name: "Move to This week" }),
    ).toBeInTheDocument();
  });

  it("opens the backlog drawer from the compact SOMEDAY More action", async () => {
    state.board = read({
      someday: [
        card({
          task_id: "7",
          reference: "T-1077",
          title: "Parked thing",
          zone: "someday",
        }),
      ],
    });
    renderBoard();
    await expandLaterRow();

    await press(screen.getByRole("button", { name: "Open backlog drawer" }));

    expect(await screen.findByTestId("backlog-drawer")).toBeInTheDocument();
  });

  it("moves a card to another zone from the card menu", async () => {
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "Write the spec" }),
      ],
    });
    const { invokeAction } = renderBoard();

    await openCardMenu("T-1043");
    await chooseMenuItem("Move to This week");

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "board_update",
        { task_id: "1", gesture: "place", zone: "this_week" },
      ),
    );
    await expandLaterRow();
    expect(
      within(region("This week")).getByText("Write the spec"),
    ).toBeInTheDocument();
  });

  it("moves a card earlier within Today with the right neighbour", async () => {
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "First" }),
        card({ task_id: "2", reference: "T-1044", title: "Second" }),
      ],
    });
    const { invokeAction } = renderBoard();

    await openCardMenu("T-1044");
    await chooseMenuItem("Move earlier");

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "board_update",
        {
          task_id: "2",
          gesture: "place",
          zone: "today",
          before_task_id: "1",
        },
      ),
    );
  });

  it("moves a card later within Today with the right neighbour", async () => {
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "First" }),
        card({ task_id: "2", reference: "T-1044", title: "Second" }),
      ],
    });
    const { invokeAction } = renderBoard();

    await openCardMenu("T-1043");
    await chooseMenuItem("Move later");

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "board_update",
        {
          task_id: "1",
          gesture: "place",
          zone: "today",
          after_task_id: "2",
        },
      ),
    );
  });

  it("round-trips the four-swatch colour override and Auto", async () => {
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "Write the spec" }),
      ],
    });
    const { invokeAction } = renderBoard();

    await openCardMenu("T-1043");
    await chooseMenuItem("Clay");

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "board_update",
        { task_id: "1", gesture: "color", color: "clay" },
      ),
    );
    expect(screen.getByTestId("whiteboard-card-1")).toHaveAttribute(
      "data-note-color",
      "clay",
    );

    await openCardMenu("T-1043");
    await chooseMenuItem("Automatic");

    await waitFor(() =>
      expect(invokeAction).toHaveBeenLastCalledWith(
        "tasks.whiteboard",
        "board_update",
        { task_id: "1", gesture: "color", color: null },
      ),
    );
    expect(screen.getByTestId("whiteboard-card-1")).toHaveAttribute(
      "data-note-color",
      "auto",
    );
  });

  it("restores a crossed-off card", async () => {
    state.board = read({
      crossed_off: [
        card({
          task_id: "5",
          reference: "T-1040",
          title: "Old thing",
          zone: "crossed_off",
          scheduled_date: "2026-10-23",
          completed_at: new Date(2026, 9, 23, 14, 5).toISOString(),
        }),
      ],
    });
    const { invokeAction } = renderBoard();

    await press(screen.getByRole("button", { name: "Restore Old thing" }));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "board_update",
        { task_id: "5", gesture: "restore" },
      ),
    );
    expect(within(region("Today")).getByText("Old thing")).toBeInTheDocument();
  });

  it("puts a failed write back where the card was and shows a quiet error", async () => {
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "Write the spec" }),
      ],
    });
    renderBoard({
      invokeAction: vi.fn(async () => {
        throw new Error("nope");
      }),
    });

    await press(
      screen.getByRole("button", { name: "Complete Write the spec" }),
    );

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/didn't stick/i);
    expect(
      within(region("Today")).getByText("Write the spec"),
    ).toBeInTheDocument();
  });

  it("marks assistant-added cards without relying on colour", () => {
    state.board = read({
      today: [
        card({
          task_id: "1",
          reference: "T-1043",
          title: "Jarvis wrote this",
          added_by: "assistant",
        }),
        card({ task_id: "2", reference: "T-1044", title: "Mine" }),
      ],
    });
    renderBoard();

    const assistantCard = screen.getByTestId("whiteboard-card-1");
    expect(
      within(assistantCard).getByText("Jarvis added this"),
    ).toBeInTheDocument();
    expect(assistantCard.className).toContain("border-dashed");
    expect(
      within(screen.getByTestId("whiteboard-card-2")).queryByText(
        "Jarvis added this",
      ),
    ).not.toBeInTheDocument();
  });

  it("leaves a clearly marked Put-today-on-the-calendar hook for ticket 5", async () => {
    mockViewport(true);
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "Write the spec" }),
      ],
    });
    const onPlanToday = vi.fn();
    const { WhiteboardView } = await import("../viewComponents/WhiteboardView");
    render(
      <ConfirmProvider>
        <ToastProvider>
          <ViewActionsProvider
            value={{
              approvePending: vi.fn(async () => {}),
              rejectPending: vi.fn(async () => {}),
              undoAction: vi.fn(async () => {}),
              invokeAction: vi.fn(async () => ({
                status: "executed",
                action_id: "a1",
              })),
            }}
          >
            <WhiteboardView
              payload={{}}
              componentId="tasks.whiteboard"
              actions={getViewComponent("tasks.whiteboard")?.actions}
              onPlanToday={onPlanToday}
            />
          </ViewActionsProvider>
        </ToastProvider>
      </ConfirmProvider>,
    );

    await press(
      screen.getByRole("button", { name: "Put today on the calendar" }),
    );
    expect(onPlanToday).toHaveBeenCalled();
  });
});

describe("WhiteboardCanvas card details and delete", () => {
  beforeEach(() => {
    mockViewport(false);
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "Write the spec" }),
      ],
    });
    vi.clearAllMocks();
    taskApi.deleteTask.mockResolvedValue(undefined);
  });

  it("opens the card's detail modal from a click on the note body", async () => {
    renderBoard();

    await press(screen.getByText("Write the spec"));

    expect(
      screen.getByRole("dialog", { name: "Task details" }),
    ).toHaveTextContent("1");
  });

  it("opens the detail modal from the card menu too", async () => {
    renderBoard();

    await openCardMenu("T-1043");
    await chooseMenuItem("Open details");

    expect(
      screen.getByRole("dialog", { name: "Task details" }),
    ).toHaveTextContent("1");
  });

  it("does not open details when a card control is pressed", async () => {
    renderBoard();

    await press(
      screen.getByRole("button", { name: "Complete Write the spec" }),
    );

    expect(
      screen.queryByRole("dialog", { name: "Task details" }),
    ).not.toBeInTheDocument();
  });

  it("opens the card options menu from a right-click on the note", async () => {
    renderBoard();

    await act(async () => {
      fireEvent.contextMenu(screen.getByTestId("whiteboard-card-1"), {
        clientX: 40,
        clientY: 60,
      });
    });

    const menu = await screen.findByRole("menu");
    expect(menu).toBeInTheDocument();
    expect(
      within(menu).getByRole("menuitem", { name: "Open details" }),
    ).toBeInTheDocument();
    expect(
      within(menu).getByRole("menuitem", { name: "Delete" }),
    ).toBeInTheDocument();
  });

  it("deletes a card from the menu once the confirmation is accepted", async () => {
    renderBoard();

    await openCardMenu("T-1043");
    await chooseMenuItem("Delete");
    expect(
      screen.getByRole("dialog", { name: "Delete task" }),
    ).toBeInTheDocument();

    await press(screen.getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(taskApi.deleteTask).toHaveBeenCalledWith("1"));
    await waitFor(() =>
      expect(screen.queryByText("Write the spec")).not.toBeInTheDocument(),
    );
    expect(screen.getByText("Deleted.")).toBeInTheDocument();
  });

  it("keeps the card when the delete confirmation is cancelled", async () => {
    renderBoard();

    await openCardMenu("T-1043");
    await chooseMenuItem("Delete");
    await press(screen.getByRole("button", { name: "Cancel" }));

    expect(taskApi.deleteTask).not.toHaveBeenCalled();
    expect(
      within(region("Today")).getByText("Write the spec"),
    ).toBeInTheDocument();
  });

  it("opens the detail modal from a tap on the phone list", async () => {
    mockViewport(true);
    renderBoard();

    await press(screen.getByText("Write the spec"));

    expect(
      screen.getByRole("dialog", { name: "Task details" }),
    ).toHaveTextContent("1");
  });
});

describe("WhiteboardCanvas mobile list", () => {
  beforeEach(() => {
    mockViewport(true);
    vi.clearAllMocks();
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "First" }),
        card({
          task_id: "2",
          reference: "T-1044",
          title: "Second",
          note_color: "sage",
        }),
      ],
      this_week: [
        card({
          task_id: "3",
          reference: "T-1045",
          title: "Later",
          zone: "this_week",
        }),
      ],
      someday: [
        card({
          task_id: "4",
          reference: "T-1046",
          title: "Someday",
          zone: "someday",
        }),
      ],
      crossed_off: [
        card({
          task_id: "5",
          reference: "T-1040",
          title: "Done",
          zone: "crossed_off",
          completed_at: new Date(2026, 9, 23, 14, 5).toISOString(),
        }),
      ],
    });
  });

  it("renders the list without canvas controls", () => {
    renderBoard();

    expect(screen.getByTestId("whiteboard-mobile-list")).toBeInTheDocument();
    expect(screen.queryByTestId("whiteboard-canvas")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /card actions for/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /^drag /i }),
    ).not.toBeInTheDocument();
  });

  it("pages This week on the phone too", async () => {
    state.board = read({ this_week: thisWeekCards(12) });
    renderBoard();

    await expandLaterRow();

    expect(thisWeekRegionCards()).toHaveLength(5);
    expect(
      within(region("This week")).queryByText("Week card 6"),
    ).not.toBeInTheDocument();
    const loadMore = screen.getByTestId("this-week-load-more");
    expect(loadMore).toHaveTextContent("Load 5 more · 7 left");

    await press(loadMore);

    expect(thisWeekRegionCards()).toHaveLength(10);
    expect(
      within(region("This week")).getByText("Week card 10"),
    ).toBeInTheDocument();
  });

  it("reorders with up/down buttons using Today neighbours", async () => {
    const { invokeAction } = renderBoard();

    await press(screen.getByRole("button", { name: "Move Second earlier" }));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "board_update",
        {
          task_id: "2",
          gesture: "place",
          zone: "today",
          before_task_id: "1",
        },
      ),
    );
  });

  it("crosses off and restores from the mobile list", async () => {
    const { invokeAction } = renderBoard();

    await press(screen.getByRole("button", { name: "Complete First" }));
    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "complete",
        { task_id: "1" },
      ),
    );

    await press(screen.getByRole("button", { name: "Restore Done" }));
    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "board_update",
        { task_id: "5", gesture: "restore" },
      ),
    );
  });

  it("offers the same compact More action on the phone", async () => {
    renderBoard();
    await expandLaterRow();

    await press(screen.getByRole("button", { name: "Open backlog drawer" }));

    expect(await screen.findByTestId("backlog-drawer")).toBeInTheDocument();
  });

  it("pages and filters the expanded backlog instead of rendering every card", async () => {
    state.board = read({ someday: somedayCards(7) });
    renderBoard();

    // Folded: no parked cards, just the row control and its count.
    expect(screen.queryAllByRole("article")).toHaveLength(0);
    const fold = screen.getByRole("button", { name: /this week & someday/i });
    expect(fold).toHaveTextContent("7");

    await expandLaterRow();

    expect(screen.getAllByRole("article")).toHaveLength(5);
    const loadMore = screen.getByTestId("someday-load-more");
    expect(loadMore).toHaveTextContent("Load 2 more · 2 left");
    await press(loadMore);
    expect(screen.getAllByRole("article")).toHaveLength(7);
    expect(screen.queryByTestId("someday-load-more")).not.toBeInTheDocument();

    searchSomeday("T-2007");
    expect(screen.getAllByRole("article")).toHaveLength(1);
    expect(screen.getByText("Parked card 7")).toBeInTheDocument();

    searchSomeday("nothing matches this");
    expect(screen.getByTestId("someday-no-match")).toHaveTextContent(
      /no someday cards match/i,
    );
  });

  it("shows a thin colour dot per card", () => {
    renderBoard();

    expect(screen.getByTestId("whiteboard-note-dot-2")).toHaveAttribute(
      "data-note-tint",
      "sage",
    );
    expect(screen.getByTestId("whiteboard-note-dot-1")).toHaveAttribute(
      "data-note-tint",
      "auto",
    );
  });
});

describe("WhiteboardCanvas SOMEDAY paging and search", () => {
  beforeEach(() => {
    mockViewport(false);
    vi.clearAllMocks();
    state.board = read({ someday: somedayCards(12) });
  });

  it("shows one page with a Load more that appends the next five in place", async () => {
    renderBoard();
    await expandLaterRow();

    expect(somedayRegionCards()).toHaveLength(5);
    expect(
      within(region("Someday")).getByText("Parked card 5"),
    ).toBeInTheDocument();
    expect(
      within(region("Someday")).queryByText("Parked card 6"),
    ).not.toBeInTheDocument();
    expect(screen.getByTestId("someday-load-more")).toHaveTextContent(
      "Load 5 more · 7 left",
    );

    await press(screen.getByTestId("someday-load-more"));

    expect(somedayRegionCards()).toHaveLength(10);
    expect(
      within(region("Someday")).getByText("Parked card 10"),
    ).toBeInTheDocument();
    expect(screen.getByTestId("someday-load-more")).toHaveTextContent(
      "Load 2 more · 2 left",
    );

    await press(screen.getByTestId("someday-load-more"));

    expect(somedayRegionCards()).toHaveLength(12);
    expect(screen.queryByTestId("someday-load-more")).not.toBeInTheDocument();
  });

  it("filters the zone live and resets paging when the query changes", async () => {
    renderBoard();
    await expandLaterRow();
    await press(screen.getByTestId("someday-load-more"));
    expect(somedayRegionCards()).toHaveLength(10);

    searchSomeday("T-2012");

    expect(somedayRegionCards()).toHaveLength(1);
    expect(
      within(region("Someday")).getByText("Parked card 12"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("someday-load-more")).not.toBeInTheDocument();

    searchSomeday("");

    // Clearing the search snaps the page back to the first five, not ten.
    expect(somedayRegionCards()).toHaveLength(5);
    expect(
      within(region("Someday")).queryByText("Parked card 6"),
    ).not.toBeInTheDocument();
    expect(screen.getByTestId("someday-load-more")).toHaveTextContent(
      "Load 5 more · 7 left",
    );
  });

  it("shows a quiet no-match state when the search matches nothing", async () => {
    renderBoard();
    await expandLaterRow();

    searchSomeday("zzz nothing parked");

    expect(screen.getByTestId("someday-no-match")).toHaveTextContent(
      /no someday cards match/i,
    );
    expect(somedayRegionCards()).toHaveLength(0);
    expect(screen.queryByTestId("someday-load-more")).not.toBeInTheDocument();
  });

  it("resets paging when the SOMEDAY zone shrinks", async () => {
    const { invokeAction } = renderBoard();
    await expandLaterRow();
    await press(screen.getByTestId("someday-load-more"));
    expect(somedayRegionCards()).toHaveLength(10);

    await press(
      within(region("Someday")).getByRole("button", {
        name: "Complete Parked card 10",
      }),
    );

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "complete",
        { task_id: "s10" },
      ),
    );
    // The list shrank by one and the page snapped back to a single page.
    await waitFor(() => expect(somedayRegionCards()).toHaveLength(5));
    expect(screen.getByTestId("someday-load-more")).toHaveTextContent(
      "Load 5 more · 6 left",
    );
  });

  it("keeps the backlog drawer action reachable next to the search", async () => {
    renderBoard();
    await expandLaterRow();

    const someday = region("Someday");
    expect(
      within(someday).getByLabelText("Search Someday cards"),
    ).toBeInTheDocument();
    await press(
      within(someday).getByRole("button", { name: "Open backlog drawer" }),
    );

    expect(await screen.findByTestId("backlog-drawer")).toBeInTheDocument();
  });
});

describe("WhiteboardCanvas THIS WEEK paging", () => {
  beforeEach(() => {
    mockViewport(false);
    vi.clearAllMocks();
    state.board = read({ this_week: thisWeekCards(12) });
  });

  it("pages This week in place instead of rendering every card", async () => {
    renderBoard();
    await expandLaterRow();

    expect(thisWeekRegionCards()).toHaveLength(5);
    expect(
      within(region("This week")).getByText("Week card 5"),
    ).toBeInTheDocument();
    expect(
      within(region("This week")).queryByText("Week card 6"),
    ).not.toBeInTheDocument();
    const loadMore = screen.getByTestId("this-week-load-more");
    expect(loadMore).toHaveTextContent("Load 5 more · 7 left");

    await press(loadMore);

    expect(thisWeekRegionCards()).toHaveLength(10);
    expect(
      within(region("This week")).getByText("Week card 10"),
    ).toBeInTheDocument();
    expect(screen.getByTestId("this-week-load-more")).toHaveTextContent(
      "Load 2 more · 2 left",
    );

    await press(screen.getByTestId("this-week-load-more"));

    expect(thisWeekRegionCards()).toHaveLength(12);
    expect(screen.queryByTestId("this-week-load-more")).not.toBeInTheDocument();
  });

  it("resets This week paging when a card leaves the zone", async () => {
    const { invokeAction } = renderBoard();
    await expandLaterRow();
    await press(screen.getByTestId("this-week-load-more"));
    expect(thisWeekRegionCards()).toHaveLength(10);

    await press(
      within(region("This week")).getByRole("button", {
        name: "Complete Week card 10",
      }),
    );

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "complete",
        { task_id: "w10" },
      ),
    );
    // The list shrank by one and the window snapped back to a single page.
    await waitFor(() => expect(thisWeekRegionCards()).toHaveLength(5));
    expect(screen.getByTestId("this-week-load-more")).toHaveTextContent(
      "Load 5 more · 6 left",
    );
  });
});

describe("WhiteboardCanvas later-row accordion", () => {
  beforeEach(() => {
    mockViewport(false);
    state.board = read();
    vi.clearAllMocks();
  });

  it("drops the folded heading when open and keeps one Hide control", async () => {
    state.board = read({
      today: [
        card({
          task_id: "1",
          reference: "T-1043",
          title: "Write the spec",
          board_rank: 1,
        }),
      ],
      this_week: [
        card({
          task_id: "2",
          reference: "T-1044",
          title: "Book the dentist",
          zone: "this_week",
        }),
      ],
      someday: [
        card({
          task_id: "3",
          reference: "T-1045",
          title: "Learn to solder",
          zone: "someday",
        }),
      ],
    });
    renderBoard();

    const bar = screen.getByRole("button", { name: /this week & someday/i });
    expect(bar).toHaveAttribute("aria-expanded", "false");

    await press(bar);

    // The heading and its row control are gone; the two panels label themselves.
    expect(screen.queryByText("This week & Someday")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /this week & someday/i }),
    ).not.toBeInTheDocument();
    expect(region("This week")).toBeInTheDocument();
    expect(region("Someday")).toBeInTheDocument();

    const hide = screen.getByRole("button", {
      name: /hide this week and someday/i,
    });
    expect(hide).toHaveAttribute("aria-expanded", "true");
    expect(hide).toHaveAttribute("aria-controls", "whiteboard-later-row");
    expect(document.getElementById("whiteboard-later-row")).not.toBeNull();
    // Focus follows the control so keyboard use never drops to the page body.
    expect(hide).toHaveFocus();

    await press(hide);

    const restored = screen.getByRole("button", {
      name: /this week & someday/i,
    });
    expect(restored).toHaveAttribute("aria-expanded", "false");
    expect(restored).toHaveTextContent(/show/i);
    expect(restored).toHaveFocus();
    expect(
      screen
        .getAllByRole("region")
        .map((item) => item.getAttribute("aria-label")),
    ).toEqual(["Today", "Crossed off"]);
  });
});

describe("WhiteboardCanvas plan-today availability", () => {
  async function renderReadOnlyBoard({
    isMobile,
    board: read,
    onPlanToday,
  }: {
    isMobile: boolean;
    board: WhiteboardRead;
    onPlanToday: () => void;
  }) {
    mockViewport(isMobile);
    state.board = read;
    const { WhiteboardView } = await import("../viewComponents/WhiteboardView");
    render(<WhiteboardView payload={{}} onPlanToday={onPlanToday} />);
  }

  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("disables Put today on the calendar on desktop when TODAY is empty", async () => {
    const onPlanToday = vi.fn();
    await renderReadOnlyBoard({
      isMobile: false,
      board: read({ someday: somedayCards(2) }),
      onPlanToday,
    });

    const button = screen.getByTestId("whiteboard-plan-today");
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("title", "Nothing on today's board");
    await press(button);
    expect(onPlanToday).not.toHaveBeenCalled();
  });

  it("leaves it enabled while TODAY has a card", async () => {
    const onPlanToday = vi.fn();
    await renderReadOnlyBoard({
      isMobile: false,
      board: read({
        today: [card({ task_id: "1", reference: "T-1043", title: "First" })],
      }),
      onPlanToday,
    });

    const button = screen.getByTestId("whiteboard-plan-today");
    expect(button).not.toBeDisabled();
    expect(button).not.toHaveAttribute("title");
    await press(button);
    expect(onPlanToday).toHaveBeenCalledTimes(1);
  });

  it("disables the sticky mobile action when TODAY is empty", async () => {
    await renderReadOnlyBoard({
      isMobile: true,
      board: read({ someday: somedayCards(2) }),
      onPlanToday: vi.fn(),
    });

    const button = screen.getByTestId("whiteboard-plan-today");
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("title", "Nothing on today's board");
  });
});

describe("ambient board actions", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    convoApi.getConversation.mockResolvedValue({
      id: "conversation",
      status: "active",
      messages: [],
    });
  });

  function renderProbe() {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const invalidate = vi.spyOn(queryClient, "invalidateQueries");
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <ConversationSpineProvider>
            <InvokeProbe />
          </ConversationSpineProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    return invalidate;
  }

  function InvokeProbe() {
    const viewActions = useViewActions();
    return (
      <button
        type="button"
        onClick={() =>
          void viewActions?.invokeAction("tasks.whiteboard", "complete", {
            task_id: "1",
          })
        }
      >
        invoke board action
      </button>
    );
  }

  it("does not refresh the Conversation for an ambient action", async () => {
    convoApi.invokeAction.mockResolvedValue({
      status: "executed",
      action_id: "action-1",
      message_id: null,
    });
    const invalidate = renderProbe();

    await press(screen.getByRole("button", { name: "invoke board action" }));
    await waitFor(() => expect(convoApi.invokeAction).toHaveBeenCalled());

    expect(invalidate).not.toHaveBeenCalledWith({
      queryKey: ["conversation"],
    });
  });

  it("still refreshes the Conversation for a non-ambient action", async () => {
    // Non-ambient writes carry a message marker (and an action id for undo).
    convoApi.invokeAction.mockResolvedValue({
      status: "executed",
      action_id: "action-2",
      message_id: "message-1",
    });
    const invalidate = renderProbe();

    await press(screen.getByRole("button", { name: "invoke board action" }));

    await waitFor(() =>
      expect(invalidate).toHaveBeenCalledWith({ queryKey: ["conversation"] }),
    );
  });
});

describe("WhiteboardCanvas coach hand-offs", () => {
  beforeEach(() => {
    mockViewport(false);
    vi.clearAllMocks();
    state.board = read({
      today: [
        card({ task_id: "1", reference: "T-1043", title: "Write the spec" }),
      ],
    });
  });

  it("opens the task detail for the task a coach suggestion names", async () => {
    coachApi.observeBoardCoach.mockResolvedValue({
      observation: null,
      ambient_line: null,
      suggestions: [COACH_SUGGESTION],
      learning_card: null,
      more: false,
    });
    renderBoard({ withCoach: true });

    await press(
      await screen.findByRole("button", { name: "open suggestion task-9" }),
    );

    expect(
      screen.getByRole("dialog", { name: "Task details" }),
    ).toHaveTextContent("task-9");
  });

  it("opens the learning detail for the card the margin names", async () => {
    coachApi.observeBoardCoach.mockResolvedValue({
      observation: null,
      ambient_line: null,
      suggestions: [],
      learning_card: COACH_LEARNING,
      more: false,
    });
    renderBoard({ withCoach: true });

    await press(
      await screen.findByRole("button", { name: "open learning learn-1" }),
    );

    expect(
      screen.getByRole("dialog", { name: "Learning details" }),
    ).toHaveTextContent("learn-1");
  });

  it("re-reads the coach once after a learning write, when its modal closes", async () => {
    coachApi.observeBoardCoach.mockResolvedValue({
      observation: null,
      ambient_line: null,
      suggestions: [],
      learning_card: COACH_LEARNING,
      more: false,
    });
    renderBoard({ withCoach: true });

    await press(
      await screen.findByRole("button", { name: "open learning learn-1" }),
    );
    // Two writes in one visit collapse to one re-read, and the read happens on
    // close, not per keystroke.
    await press(screen.getByRole("button", { name: "learning write" }));
    await press(screen.getByRole("button", { name: "learning write" }));
    expect(observeTriggers("board_changed")).toBe(0);

    await press(screen.getByRole("button", { name: "learning close" }));

    await waitFor(() =>
      expect(coachApi.observeBoardCoach).toHaveBeenCalledWith(
        { date: "2026-10-23", trigger: "board_changed" },
        expect.any(AbortSignal),
      ),
    );
    expect(observeTriggers("board_changed")).toBe(1);
  });
});
