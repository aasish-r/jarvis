import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ConfirmProvider, ToastProvider } from "../ui";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../viewComponents/ViewActionsContext";
import { ViewComponentHost } from "../viewComponents/ViewComponentHost";
import { PlannerHandoffProvider } from "../components/PlannerHandoff";
import { suggestPlan } from "../api/planner";
import type { BoardCard, BoardZone, WhiteboardRead } from "../types/whiteboard";
import "../viewComponents";

const client = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../api/client", () => ({
  default: { get: client.get, post: client.post },
  awaitReconciled: vi.fn(async (response: { data: unknown }) => response.data),
}));

const boardState = vi.hoisted(() => ({ board: null as WhiteboardRead | null }));

vi.mock("../hooks/useWhiteboard", () => ({
  useWhiteboard: () => ({ board: boardState.board, loading: false }),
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
    date: "2026-10-24",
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

function actions(): ViewActions {
  return {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction: vi.fn(async () => ({ status: "executed" })),
  };
}

function LocationProbe() {
  const location = useLocation();
  return (
    <>
      <span data-testid="path">{location.pathname}</span>
      <span data-testid="search">{location.search}</span>
      <span data-testid="state">{JSON.stringify(location.state)}</span>
    </>
  );
}

function renderBoard() {
  render(
    <ConfirmProvider>
      <ToastProvider>
        <ViewActionsProvider value={actions()}>
          <MemoryRouter initialEntries={["/"]}>
            <PlannerHandoffProvider>
              <ViewComponentHost componentId="tasks.whiteboard" payload={{}} />
            </PlannerHandoffProvider>
            <LocationProbe />
          </MemoryRouter>
        </ViewActionsProvider>
      </ToastProvider>
    </ConfirmProvider>,
  );
}

describe("PlannerHandoff", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockViewport(false);
    boardState.board = read({
      today: [
        card({ task_id: "task-1", title: "Write the spec" }),
        card({ task_id: "task-2", title: "Review the diff" }),
      ],
    });
  });

  it("sends the board's TODAY order straight to the Planner, with no modal", async () => {
    renderBoard();

    fireEvent.click(
      screen.getByRole("button", { name: "Put today on the calendar" }),
    );

    expect(screen.getByTestId("path")).toHaveTextContent("/planner");
    expect(screen.getByTestId("search")).toHaveTextContent("from=board");
    const state = JSON.parse(screen.getByTestId("state").textContent ?? "{}");
    expect(state).toEqual({
      taskIds: ["task-1", "task-2"],
      date: "2026-10-24",
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

describe("suggestPlan task ids", () => {
  const suggested = {
    date: "2026-10-24",
    blocks: [
      {
        starts_at: "09:00",
        ends_at: "09:30",
        block_type: "focus",
        life_area: "work",
        task_ids: ["task-1"],
      },
    ],
    skipped_tasks: [],
  };

  beforeEach(() => {
    vi.clearAllMocks();
    client.post.mockResolvedValue({ data: suggested });
  });

  it("calls the deterministic suggestion endpoint once with the day", async () => {
    await suggestPlan("2026-10-24");

    expect(client.post).toHaveBeenCalledTimes(1);
    expect(client.post).toHaveBeenCalledWith("/planner/suggest", {
      date: "2026-10-24",
      task_ids: undefined,
    });
    expect(client.post).not.toHaveBeenCalledWith(
      "/planner/ai-plan",
      expect.anything(),
    );
  });

  it("passes the board's ordered TODAY ids through", async () => {
    await suggestPlan("2026-10-24", ["task-2", "task-1"]);

    expect(client.post).toHaveBeenCalledWith("/planner/suggest", {
      date: "2026-10-24",
      task_ids: ["task-2", "task-1"],
    });
    expect(client.post).not.toHaveBeenCalledWith(
      "/planner/ai-plan",
      expect.anything(),
    );
  });
});
