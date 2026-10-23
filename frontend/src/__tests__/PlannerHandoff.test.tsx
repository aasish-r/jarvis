import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../ui";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../viewComponents/ViewActionsContext";
import { ViewComponentHost } from "../viewComponents/ViewComponentHost";
import { PlannerHandoffProvider } from "../components/PlannerHandoff";
import { generateAiPlan } from "../api/planner";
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
    <ToastProvider>
      <ViewActionsProvider value={actions()}>
        <MemoryRouter initialEntries={["/"]}>
          <PlannerHandoffProvider>
            <ViewComponentHost componentId="tasks.whiteboard" payload={{}} />
          </PlannerHandoffProvider>
          <LocationProbe />
        </MemoryRouter>
      </ViewActionsProvider>
    </ToastProvider>,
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

describe("generateAiPlan task ids", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    client.post.mockResolvedValue({ data: { error: false, attempts: 1 } });
  });

  it("leaves the request unchanged when no task ids are supplied", async () => {
    await generateAiPlan("2026-10-24");

    expect(client.post).toHaveBeenCalledWith("/planner/ai-plan", {
      date: "2026-10-24",
      planning_answer: undefined,
      task_ids: undefined,
    });
  });

  it("passes the board's ordered task ids through", async () => {
    await generateAiPlan("2026-10-24", "Protect the writing", [
      "task-2",
      "task-1",
    ]);

    expect(client.post).toHaveBeenCalledWith("/planner/ai-plan", {
      date: "2026-10-24",
      planning_answer: "Protect the writing",
      task_ids: ["task-2", "task-1"],
    });
  });
});
