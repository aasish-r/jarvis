import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi, type Mock } from "vitest";
import type { BoardRankResponse } from "../api/coaching";
import type { InvokeActionResult } from "../types/conversation";
import { ToastProvider } from "../ui";
import type {
  BoardCard,
  BoardCoachOrderEntry,
  BoardOrderMode,
  WhiteboardRead,
} from "../types/whiteboard";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../viewComponents/ViewActionsContext";
import { BacklogDrawer } from "../components/BacklogDrawer";

const coachApi = vi.hoisted(() => ({ rankBoardCoach: vi.fn() }));

vi.mock("../api/coaching", () => coachApi);

function card(overrides: Partial<BoardCard>): BoardCard {
  return {
    task_id: "t1",
    reference: "T-1001",
    title: "Untitled card",
    zone: "someday",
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

function board({
  orderMode = "coach",
  someday,
  coachOrder = null,
}: {
  orderMode?: BoardOrderMode;
  someday: BoardCard[];
  coachOrder?: BoardCoachOrderEntry[] | null;
}): WhiteboardRead {
  return {
    date: "2026-10-23",
    order_mode: orderMode,
    zones: { today: [], this_week: [], someday, crossed_off: [] },
    counts: {
      today: 0,
      this_week: 0,
      someday: someday.length,
      crossed_off: 0,
    },
    coach_order: coachOrder,
  };
}

const PARKED_CARDS = [
  card({ task_id: "b", reference: "T-2002", title: "Second parked" }),
  card({ task_id: "a", reference: "T-2001", title: "First parked" }),
];

const COACH_ORDER: BoardCoachOrderEntry[] = [
  { task_id: "a", reason: "Parked 21 days" },
  { task_id: "b", reason: "Moved 4×" },
];

type InvokeBoardAction = (
  componentId: string,
  actionId: string,
  params: Record<string, unknown>,
) => Promise<InvokeActionResult>;

interface DrawerMocks {
  invokeAction: Mock<InvokeBoardAction>;
  undoAction: Mock<(actionId: string) => Promise<void>>;
}

function renderDrawer(
  read: WhiteboardRead,
  {
    invokeAction = vi.fn<InvokeBoardAction>(async () => ({
      status: "executed",
      action_id: "act-1",
    })),
    undoAction = vi.fn<(actionId: string) => Promise<void>>(async () => {}),
  }: Partial<DrawerMocks> = {},
  onClose = vi.fn(),
): DrawerMocks {
  const actions: ViewActions = {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction,
    invokeAction,
  };
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <ToastProvider>
        <ViewActionsProvider value={actions}>
          <BacklogDrawer
            open
            onClose={onClose}
            board={read}
            componentId="tasks.whiteboard"
            actions={{
              capture: { capability: "tasks.create", label: "Capture" },
              board_update: { capability: "tasks.board_update", label: "Move" },
              complete: { capability: "tasks.complete", label: "Complete" },
            }}
          />
        </ViewActionsProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
  return { invokeAction, undoAction };
}

async function press(element: HTMLElement) {
  await act(async () => {
    fireEvent.click(element);
  });
}

/**
 * The drawer disables reorder and Use coach order until the Coach ranking has
 * settled; tests that exercise those controls wait for the loading line to go.
 */
async function waitForRankingToSettle() {
  await waitFor(() =>
    expect(
      screen.queryByTestId("backlog-rank-loading"),
    ).not.toBeInTheDocument(),
  );
}

function drawerCards() {
  return screen
    .getAllByTestId(/^backlog-card-/)
    .map((element) => element.getAttribute("data-title"));
}

beforeEach(() => {
  coachApi.rankBoardCoach.mockReset();
  coachApi.rankBoardCoach.mockImplementation(() => new Promise(() => {}));
});

describe("BacklogDrawer", () => {
  it("opens in Coach order with a one-line reason per card", () => {
    renderDrawer(board({ someday: PARKED_CARDS, coachOrder: COACH_ORDER }));

    expect(screen.getByTestId("backlog-drawer")).toBeInTheDocument();
    expect(drawerCards()).toEqual(["First parked", "Second parked"]);
    expect(screen.getByText("Parked 21 days")).toBeInTheDocument();
    expect(screen.getByText("Moved 4×")).toBeInTheDocument();
    expect(screen.getByTestId("backlog-counts")).toHaveTextContent(
      "2 of 2 parked",
    );
    expect(screen.getByTestId("backlog-counts")).toHaveTextContent(
      "older than two weeks",
    );
  });

  it("only ever shows the SOMEDAY drawer, never TODAY", () => {
    const read = board({ someday: PARKED_CARDS, coachOrder: COACH_ORDER });
    read.zones.today = [
      card({ task_id: "today-1", title: "Today card", zone: "today" }),
    ];
    renderDrawer(read);

    expect(screen.queryByText("Today card")).not.toBeInTheDocument();
    expect(drawerCards()).toEqual(["First parked", "Second parked"]);
  });

  it("explains the coach order without calling it deterministic", async () => {
    renderDrawer(board({ someday: PARKED_CARDS, coachOrder: COACH_ORDER }));

    expect(screen.queryByTestId("backlog-why")).not.toBeInTheDocument();
    await press(screen.getByRole("button", { name: "Why this order?" }));

    const why = screen.getByTestId("backlog-why");
    expect(why).toHaveTextContent(/your own board/i);
    expect(why).toHaveTextContent(/due dates/i);
    expect(why).not.toHaveTextContent(/deterministic/i);
  });

  it("shows the model coach ranking with its reasons once it loads", async () => {
    coachApi.rankBoardCoach.mockResolvedValue({
      date: "2026-10-23",
      source: "model",
      ranking: [
        { task_id: "a", reason: "Due today" },
        { task_id: "b", reason: "Parked 30 days" },
      ],
      generated_at: "2026-10-23T09:00:00Z",
    });
    renderDrawer(board({ someday: PARKED_CARDS }));

    expect(await screen.findByText("Due today")).toBeInTheDocument();
    expect(drawerCards()).toEqual(["First parked", "Second parked"]);
    expect(coachApi.rankBoardCoach).toHaveBeenCalledWith({
      date: "2026-10-23",
    });
    expect(
      screen.queryByTestId("backlog-rank-fallback"),
    ).not.toBeInTheDocument();
  });

  it("marks a fallback ranking quietly", async () => {
    coachApi.rankBoardCoach.mockResolvedValue({
      date: "2026-10-23",
      source: "fallback",
      ranking: COACH_ORDER,
      generated_at: "2026-10-23T09:00:00Z",
    });
    renderDrawer(board({ someday: PARKED_CARDS }));

    const fallback = await screen.findByTestId("backlog-rank-fallback");
    expect(fallback).toHaveTextContent(/fallback/i);
    expect(drawerCards()).toEqual(["First parked", "Second parked"]);
  });

  it("shows a quiet loading state while the model ranks", () => {
    renderDrawer(board({ someday: PARKED_CARDS, coachOrder: COACH_ORDER }));

    expect(screen.getByText(/ranking your backlog/i)).toBeInTheDocument();
  });

  it("disables reorder and Use coach order until the ranking settles", async () => {
    // F-05: clicking ↑/↓ while "Ranking your backlog…" showed silently
    // switched the drawer to My order and abandoned the coach view.
    let settleRanking!: (value: BoardRankResponse) => void;
    coachApi.rankBoardCoach.mockImplementation(
      () =>
        new Promise<BoardRankResponse>((resolve) => {
          settleRanking = resolve;
        }),
    );
    const { invokeAction } = renderDrawer(
      board({ someday: PARKED_CARDS, coachOrder: COACH_ORDER }),
    );

    expect(screen.getByTestId("backlog-rank-loading")).toBeInTheDocument();
    const earlier = screen.getByRole("button", {
      name: "Move Second parked earlier",
    });
    const later = screen.getByRole("button", {
      name: "Move First parked later",
    });
    const useCoachOrder = screen.getByRole("button", {
      name: "Use coach order",
    });
    expect(earlier).toBeDisabled();
    expect(later).toBeDisabled();
    expect(useCoachOrder).toBeDisabled();

    // A disabled arrow is inert: no write and no silent switch to My order.
    await press(earlier);
    expect(invokeAction).not.toHaveBeenCalled();
    expect(screen.getByTestId("backlog-mode-coach")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(
      screen.queryByText(/switched to your order/i),
    ).not.toBeInTheDocument();

    await act(async () => {
      settleRanking({
        date: "2026-10-23",
        source: "model",
        ranking: COACH_ORDER,
        generated_at: "2026-10-23T09:00:00Z",
      });
    });
    await waitForRankingToSettle();

    expect(
      screen.getByRole("button", { name: "Move Second parked earlier" }),
    ).not.toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Use coach order" }),
    ).not.toBeDisabled();
  });

  it("refetches the ranking after a board write", async () => {
    coachApi.rankBoardCoach.mockResolvedValue({
      date: "2026-10-23",
      source: "model",
      ranking: COACH_ORDER,
      generated_at: "2026-10-23T09:00:00Z",
    });
    renderDrawer(board({ someday: PARKED_CARDS, coachOrder: COACH_ORDER }));

    await waitFor(() =>
      expect(coachApi.rankBoardCoach).toHaveBeenCalledTimes(1),
    );
    await waitForRankingToSettle();
    await press(
      screen.getByRole("button", { name: "Move Second parked earlier" }),
    );
    await waitFor(() =>
      expect(coachApi.rankBoardCoach).toHaveBeenCalledTimes(2),
    );
  });

  it("copies the model coach order when using it", async () => {
    coachApi.rankBoardCoach.mockResolvedValue({
      date: "2026-10-23",
      source: "model",
      ranking: [
        { task_id: "a", reason: "Due today" },
        { task_id: "b", reason: "Parked 30 days" },
      ],
      generated_at: "2026-10-23T09:00:00Z",
    });
    const invokeAction = vi.fn(async () => ({
      status: "executed",
      action_id: "act-1",
    }));
    renderDrawer(board({ someday: PARKED_CARDS }), { invokeAction });

    await screen.findByText("Due today");
    await press(screen.getByRole("button", { name: "My order" }));
    await press(screen.getByRole("button", { name: "Use coach order" }));

    await waitFor(() => expect(invokeAction).toHaveBeenCalledTimes(2));
    expect(invokeAction).toHaveBeenNthCalledWith(
      1,
      "tasks.whiteboard",
      "board_update",
      { task_id: "a", gesture: "place", zone: "someday", before_task_id: "b" },
    );
    expect(invokeAction).toHaveBeenNthCalledWith(
      2,
      "tasks.whiteboard",
      "board_update",
      {
        task_id: "b",
        gesture: "place",
        zone: "someday",
        after_task_id: "a",
      },
    );
  });

  it("switches to My order and marks the coach's top pick without moving it", async () => {
    const mine = [
      card({ task_id: "b", title: "Second parked", board_rank: 1 }),
      card({ task_id: "a", title: "First parked", board_rank: 2 }),
    ];
    renderDrawer(
      board({ orderMode: "mine", someday: mine, coachOrder: COACH_ORDER }),
    );

    // My order renders the board rank order.
    expect(drawerCards()).toEqual(["Second parked", "First parked"]);
    const chip = screen.getByTestId("start-here-chip");
    expect(chip).toHaveTextContent("Start here");
    expect(chip).toHaveTextContent("Parked 21 days");
    // The chip is a marker only; nothing was written.
    expect(drawerCards()).toEqual(["Second parked", "First parked"]);
  });

  it("hides the Start here chip while the coach order is showing", () => {
    renderDrawer(board({ someday: PARKED_CARDS, coachOrder: COACH_ORDER }));

    expect(screen.queryByTestId("start-here-chip")).not.toBeInTheDocument();
  });

  it("reorders through board_update and switches to My order", async () => {
    coachApi.rankBoardCoach.mockResolvedValue({
      date: "2026-10-23",
      source: "model",
      ranking: COACH_ORDER,
      generated_at: "2026-10-23T09:00:00Z",
    });
    const { invokeAction, undoAction } = renderDrawer(
      board({ someday: PARKED_CARDS, coachOrder: COACH_ORDER }),
    );
    await waitForRankingToSettle();

    await press(
      screen.getByRole("button", { name: "Move Second parked earlier" }),
    );

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "tasks.whiteboard",
        "board_update",
        {
          task_id: "b",
          gesture: "place",
          zone: "someday",
          before_task_id: "a",
        },
      ),
    );
    expect(screen.getByTestId("backlog-mode-mine")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByText(/switched to your order/i)).toBeInTheDocument();
    expect(drawerCards()).toEqual(["Second parked", "First parked"]);

    await press(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(undoAction).toHaveBeenCalledWith("act-1"));
  });

  it("copies a differing model order before moving, then moves once without an error", async () => {
    coachApi.rankBoardCoach.mockResolvedValue({
      date: "2026-10-23",
      source: "model",
      ranking: [
        { task_id: "a", reason: "Due today" },
        { task_id: "b", reason: "Parked 30 days" },
      ],
      generated_at: "2026-10-23T09:00:00Z",
    });
    // Persisted ranks say [b, a] while the model coach order says [a, b].
    const ranked = [
      card({ task_id: "b", title: "Second parked", board_rank: 1 }),
      card({ task_id: "a", title: "First parked", board_rank: 2 }),
    ];
    let calls = 0;
    const invokeAction = vi.fn(async () => ({
      status: "executed",
      action_id: `act-${++calls}`,
    }));
    const undoAction = vi.fn<(actionId: string) => Promise<void>>(
      async () => {},
    );
    renderDrawer(board({ orderMode: "coach", someday: ranked }), {
      invokeAction,
      undoAction,
    });
    await screen.findByText("Due today");

    await press(
      screen.getByRole("button", { name: "Move Second parked earlier" }),
    );

    // Copy the displayed coach order ([a, b]) into ranks, then move b earlier.
    await waitFor(() => expect(invokeAction).toHaveBeenCalledTimes(3));
    expect(invokeAction).toHaveBeenNthCalledWith(
      1,
      "tasks.whiteboard",
      "board_update",
      { task_id: "a", gesture: "place", zone: "someday", before_task_id: "b" },
    );
    expect(invokeAction).toHaveBeenNthCalledWith(
      2,
      "tasks.whiteboard",
      "board_update",
      {
        task_id: "b",
        gesture: "place",
        zone: "someday",
        after_task_id: "a",
      },
    );
    expect(invokeAction).toHaveBeenNthCalledWith(
      3,
      "tasks.whiteboard",
      "board_update",
      { task_id: "b", gesture: "place", zone: "someday", before_task_id: "a" },
    );

    // One clear toast, no error toast, and the moved order is shown.
    expect(screen.getAllByText(/switched to your order/i)).toHaveLength(1);
    expect(screen.queryByText(/didn't stick/i)).not.toBeInTheDocument();
    expect(screen.getByTestId("backlog-mode-mine")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(drawerCards()).toEqual(["Second parked", "First parked"]);

    // Undo reverses the move first, then the silent copy chain.
    await press(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(undoAction).toHaveBeenCalledTimes(3));
    expect(undoAction).toHaveBeenNthCalledWith(1, "act-3");
    expect(undoAction).toHaveBeenNthCalledWith(2, "act-2");
    expect(undoAction).toHaveBeenNthCalledWith(3, "act-1");
  });

  it("reverts and shows one quiet error when the internal copy fails", async () => {
    coachApi.rankBoardCoach.mockResolvedValue({
      date: "2026-10-23",
      source: "model",
      ranking: [
        { task_id: "a", reason: "Due today" },
        { task_id: "b", reason: "Parked 30 days" },
      ],
      generated_at: "2026-10-23T09:00:00Z",
    });
    const ranked = [
      card({ task_id: "b", title: "Second parked", board_rank: 1 }),
      card({ task_id: "a", title: "First parked", board_rank: 2 }),
    ];
    const invokeAction = vi.fn(async () => {
      throw new Error("422");
    });
    renderDrawer(board({ orderMode: "coach", someday: ranked }), {
      invokeAction,
    });
    await screen.findByText("Due today");

    await press(
      screen.getByRole("button", { name: "Move Second parked earlier" }),
    );

    expect(await screen.findByText(/didn't stick/i)).toBeInTheDocument();
    expect(
      screen.queryByText(/switched to your order/i),
    ).not.toBeInTheDocument();
    // Only the failed copy attempt ran; the move was never attempted.
    expect(invokeAction).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("backlog-mode-coach")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    // The optimistic order is back to the model coach order, not a half-copy.
    expect(drawerCards()).toEqual(["First parked", "Second parked"]);
  });

  it("copies even when the model order matches the client order with null ranks", async () => {
    // The real failing case: every board_rank is null, the drawer cards are
    // already in the model's order, but the server orders null ranks by
    // created_at, so the client cannot know the neighbour validity.
    coachApi.rankBoardCoach.mockResolvedValue({
      date: "2026-10-23",
      source: "model",
      ranking: [
        { task_id: "a", reason: "Due today" },
        { task_id: "b", reason: "Parked 30 days" },
      ],
      generated_at: "2026-10-23T09:00:00Z",
    });
    const cards = [
      card({ task_id: "a", title: "First parked" }),
      card({ task_id: "b", title: "Second parked" }),
    ];
    let calls = 0;
    const invokeAction = vi.fn(async () => ({
      status: "executed",
      action_id: `act-${++calls}`,
    }));
    const undoAction = vi.fn<(actionId: string) => Promise<void>>(
      async () => {},
    );
    renderDrawer(board({ someday: cards }), { invokeAction, undoAction });
    await screen.findByText("Due today");

    await press(
      screen.getByRole("button", { name: "Move Second parked earlier" }),
    );

    // Copy the whole displayed order first (both cards get a rank)…
    await waitFor(() => expect(invokeAction).toHaveBeenCalledTimes(3));
    expect(invokeAction).toHaveBeenNthCalledWith(
      1,
      "tasks.whiteboard",
      "board_update",
      { task_id: "a", gesture: "place", zone: "someday", before_task_id: "b" },
    );
    expect(invokeAction).toHaveBeenNthCalledWith(
      2,
      "tasks.whiteboard",
      "board_update",
      {
        task_id: "b",
        gesture: "place",
        zone: "someday",
        after_task_id: "a",
      },
    );
    // …then apply the requested one-step move on the consistent order.
    expect(invokeAction).toHaveBeenNthCalledWith(
      3,
      "tasks.whiteboard",
      "board_update",
      { task_id: "b", gesture: "place", zone: "someday", before_task_id: "a" },
    );

    expect(screen.getAllByText(/switched to your order/i)).toHaveLength(1);
    expect(screen.queryByText(/didn't stick/i)).not.toBeInTheDocument();
    expect(drawerCards()).toEqual(["Second parked", "First parked"]);

    await press(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(undoAction).toHaveBeenCalledTimes(3));
    expect(undoAction).toHaveBeenNthCalledWith(1, "act-3");
    expect(undoAction).toHaveBeenNthCalledWith(2, "act-2");
    expect(undoAction).toHaveBeenNthCalledWith(3, "act-1");
  });

  it("copies a longer null-rank order as a single-neighbour chain", async () => {
    coachApi.rankBoardCoach.mockResolvedValue({
      date: "2026-10-23",
      source: "model",
      ranking: [
        { task_id: "a", reason: "Due today" },
        { task_id: "b", reason: "Parked 30 days" },
        { task_id: "c", reason: "Moved 4×" },
      ],
      generated_at: "2026-10-23T09:00:00Z",
    });
    const cards = [
      card({ task_id: "a", title: "First parked" }),
      card({ task_id: "b", title: "Second parked" }),
      card({ task_id: "c", title: "Third parked" }),
    ];
    let calls = 0;
    const invokeAction = vi.fn(async () => ({
      status: "executed",
      action_id: `act-${++calls}`,
    }));
    renderDrawer(board({ someday: cards }), { invokeAction });
    await screen.findByText("Due today");

    await press(
      screen.getByRole("button", { name: "Move Third parked earlier" }),
    );

    await waitFor(() => expect(invokeAction).toHaveBeenCalledTimes(4));
    // First card goes above the second, then each card follows the one before.
    expect(invokeAction).toHaveBeenNthCalledWith(
      1,
      "tasks.whiteboard",
      "board_update",
      { task_id: "a", gesture: "place", zone: "someday", before_task_id: "b" },
    );
    expect(invokeAction).toHaveBeenNthCalledWith(
      2,
      "tasks.whiteboard",
      "board_update",
      {
        task_id: "b",
        gesture: "place",
        zone: "someday",
        after_task_id: "a",
      },
    );
    expect(invokeAction).toHaveBeenNthCalledWith(
      3,
      "tasks.whiteboard",
      "board_update",
      {
        task_id: "c",
        gesture: "place",
        zone: "someday",
        after_task_id: "b",
      },
    );
    // Then the requested one-step move on the now-ranked order.
    expect(invokeAction).toHaveBeenNthCalledWith(
      4,
      "tasks.whiteboard",
      "board_update",
      {
        task_id: "c",
        gesture: "place",
        zone: "someday",
        after_task_id: "a",
        before_task_id: "b",
      },
    );

    expect(screen.queryByText(/didn't stick/i)).not.toBeInTheDocument();
    expect(drawerCards()).toEqual([
      "First parked",
      "Third parked",
      "Second parked",
    ]);
  });

  it("keeps the My order reorder path as a single positioned move", async () => {
    const { invokeAction } = renderDrawer(
      board({
        orderMode: "mine",
        someday: [
          card({ task_id: "b", title: "Second parked", board_rank: 1 }),
          card({ task_id: "a", title: "First parked", board_rank: 2 }),
        ],
      }),
    );

    await press(
      screen.getByRole("button", { name: "Move First parked earlier" }),
    );

    await waitFor(() => expect(invokeAction).toHaveBeenCalledTimes(1));
    expect(invokeAction).toHaveBeenCalledWith(
      "tasks.whiteboard",
      "board_update",
      { task_id: "a", gesture: "place", zone: "someday", before_task_id: "b" },
    );
    expect(screen.queryByText(/didn't stick/i)).not.toBeInTheDocument();
    expect(drawerCards()).toEqual(["First parked", "Second parked"]);
  });

  it("treats the first reorder as the user taking over", async () => {
    coachApi.rankBoardCoach.mockResolvedValue({
      date: "2026-10-23",
      source: "model",
      ranking: COACH_ORDER,
      generated_at: "2026-10-23T09:00:00Z",
    });
    renderDrawer(board({ someday: PARKED_CARDS, coachOrder: COACH_ORDER }));
    await waitForRankingToSettle();

    await press(
      screen.getByRole("button", { name: "Move Second parked earlier" }),
    );

    expect(screen.getByTestId("backlog-mode-mine")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByTestId("start-here-chip")).toHaveTextContent(
      "Parked 21 days",
    );
  });

  it("copies the coach order to My order with an undoable chain", async () => {
    let calls = 0;
    const invokeAction = vi.fn(async () => ({
      status: "executed",
      action_id: `act-${++calls}`,
    }));
    const undoAction = vi.fn<(actionId: string) => Promise<void>>(
      async () => {},
    );
    renderDrawer(
      board({
        orderMode: "mine",
        someday: [
          card({ task_id: "b", title: "Second parked", board_rank: 1 }),
          card({ task_id: "a", title: "First parked", board_rank: 2 }),
        ],
        coachOrder: COACH_ORDER,
      }),
      { invokeAction, undoAction },
    );

    await press(screen.getByRole("button", { name: "Use coach order" }));

    await waitFor(() => expect(invokeAction).toHaveBeenCalledTimes(2));
    expect(invokeAction).toHaveBeenNthCalledWith(
      1,
      "tasks.whiteboard",
      "board_update",
      { task_id: "a", gesture: "place", zone: "someday", before_task_id: "b" },
    );
    expect(invokeAction).toHaveBeenNthCalledWith(
      2,
      "tasks.whiteboard",
      "board_update",
      {
        task_id: "b",
        gesture: "place",
        zone: "someday",
        after_task_id: "a",
      },
    );
    expect(drawerCards()).toEqual(["First parked", "Second parked"]);

    await press(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(undoAction).toHaveBeenCalledTimes(2));
    expect(undoAction).toHaveBeenNthCalledWith(1, "act-2");
    expect(undoAction).toHaveBeenNthCalledWith(2, "act-1");
  });

  it("searches by title, reference and life area with honest N of M counts", async () => {
    const cards = [
      card({
        task_id: "s1",
        reference: "T-3001",
        title: "Write the release note",
        life_area: "work",
      }),
      card({
        task_id: "s2",
        reference: "T-3002",
        title: "Garden plans",
        life_area: "personal",
      }),
      card({
        task_id: "s3",
        reference: "T-3003",
        title: "Book the dentist",
        life_area: "work",
      }),
    ];
    renderDrawer(board({ someday: cards }));

    expect(screen.getByTestId("backlog-counts")).toHaveTextContent(
      "3 of 3 parked",
    );

    // Title, case-insensitive.
    fireEvent.change(screen.getByLabelText("Search backlog"), {
      target: { value: "GARDEN" },
    });
    expect(drawerCards()).toEqual(["Garden plans"]);
    expect(screen.getByTestId("backlog-counts")).toHaveTextContent(
      "1 of 3 parked",
    );

    // Reference.
    fireEvent.change(screen.getByLabelText("Search backlog"), {
      target: { value: "T-3003" },
    });
    expect(drawerCards()).toEqual(["Book the dentist"]);

    // Life area.
    fireEvent.change(screen.getByLabelText("Search backlog"), {
      target: { value: "personal" },
    });
    expect(drawerCards()).toEqual(["Garden plans"]);

    // Clearing restores every card.
    fireEvent.change(screen.getByLabelText("Search backlog"), {
      target: { value: "" },
    });
    expect(screen.getAllByTestId(/^backlog-card-/)).toHaveLength(3);
    expect(screen.getByTestId("backlog-counts")).toHaveTextContent(
      "3 of 3 parked",
    );
  });

  it("shows a no-match empty state instead of a blank drawer", () => {
    renderDrawer(board({ someday: PARKED_CARDS, coachOrder: COACH_ORDER }));

    fireEvent.change(screen.getByLabelText("Search backlog"), {
      target: { value: "nothing like this" },
    });

    expect(screen.getByTestId("backlog-empty")).toHaveTextContent(
      /no parked cards match/i,
    );
    expect(screen.getByTestId("backlog-counts")).toHaveTextContent(
      "0 of 2 parked",
    );
    expect(screen.queryByTestId(/^backlog-card-/)).not.toBeInTheDocument();
  });

  it("closes without writing anything", async () => {
    const onClose = vi.fn();
    const { invokeAction } = renderDrawer(
      board({ someday: PARKED_CARDS, coachOrder: COACH_ORDER }),
      {},
      onClose,
    );

    await press(screen.getByRole("button", { name: "Close" }));

    expect(onClose).toHaveBeenCalled();
    expect(invokeAction).not.toHaveBeenCalled();
  });
});
