import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { describe, expect, it, vi, type Mock } from "vitest";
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
            plan_day: { capability: "planner.plan_day", label: "Plan day" },
          }}
        />
      </ViewActionsProvider>
    </ToastProvider>,
  );
  return { invokeAction, undoAction };
}

async function press(element: HTMLElement) {
  await act(async () => {
    fireEvent.click(element);
  });
}

function drawerCards() {
  return screen
    .getAllByTestId(/^backlog-card-/)
    .map((element) => element.getAttribute("data-title"));
}

describe("BacklogDrawer", () => {
  it("opens in Coach order with a one-line reason per card", () => {
    renderDrawer(board({ someday: PARKED_CARDS, coachOrder: COACH_ORDER }));

    expect(screen.getByTestId("backlog-drawer")).toBeInTheDocument();
    expect(drawerCards()).toEqual(["First parked", "Second parked"]);
    expect(screen.getByText("Parked 21 days")).toBeInTheDocument();
    expect(screen.getByText("Moved 4×")).toBeInTheDocument();
    expect(screen.getByTestId("backlog-counts")).toHaveTextContent("2 parked");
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

  it("explains the deterministic order behind a disclosure", async () => {
    renderDrawer(board({ someday: PARKED_CARDS, coachOrder: COACH_ORDER }));

    expect(screen.queryByTestId("backlog-why")).not.toBeInTheDocument();
    await press(screen.getByRole("button", { name: "Why this order?" }));

    const why = screen.getByTestId("backlog-why");
    expect(why).toHaveTextContent(/due within seven days/i);
    expect(why).toHaveTextContent(/parked/i);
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
    const { invokeAction, undoAction } = renderDrawer(
      board({ someday: PARKED_CARDS, coachOrder: COACH_ORDER }),
    );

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

  it("treats the first reorder as the user taking over", async () => {
    renderDrawer(board({ someday: PARKED_CARDS, coachOrder: COACH_ORDER }));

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
