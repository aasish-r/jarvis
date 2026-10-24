import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../ui";

const { createDispositionMock } = vi.hoisted(() => ({
  createDispositionMock: vi.fn(),
}));

vi.mock("../../api/coaching", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/coaching")>();
  return { ...actual, createDisposition: createDispositionMock };
});

const dnd = vi.hoisted(() => ({
  onDragEnd: null as ((event: unknown) => void) | null,
  dragDisabled: {} as Record<string, boolean>,
}));

vi.mock("@dnd-kit/core", () => ({
  useDraggable: (args: { id?: string; disabled?: boolean }) => {
    if (args.id) dnd.dragDisabled[args.id] = args.disabled ?? false;
    return {
      attributes: {},
      listeners: {},
      setNodeRef: vi.fn(),
      transform: null,
      isDragging: false,
    };
  },
}));

vi.mock("../../components/WorkspaceDnd", () => ({
  WorkspaceDnd: ({
    children,
    onDragEnd,
  }: {
    children: ReactNode;
    onDragEnd: (event: unknown) => void;
  }) => {
    dnd.onDragEnd = onDragEnd;
    return <div data-testid="workspace-dnd">{children}</div>;
  },
}));

const dayPlan = {
  date: "2026-09-21",
  scheduled_blocks: [
    {
      id: "b1",
      title: "Deep work",
      starts_at: "2026-09-21T09:00:00",
      ends_at: "2026-09-21T11:00:00",
      block_type: "focus",
      source: "manual",
      status: "planned",
      life_area: "work",
      effort_category: "deep_work",
      notes: null,
      goal: null,
      tasks: [],
      series_id: "s1",
      recurrence: {
        freq: "weekly",
        interval: 1,
        weekdays: [0, 2, 4],
        month_day: null,
        until: null,
        count: null,
      },
    },
    {
      id: "b2",
      title: "Morning writing",
      starts_at: "2026-09-21T07:00:00",
      ends_at: "2026-09-21T07:30:00",
      block_type: "focus",
      source: "manual",
      status: "done",
      life_area: "personal",
      effort_category: null,
      notes: null,
      goal: null,
      tasks: [],
    },
    {
      id: "b3",
      title: "Focus block",
      starts_at: new Date(Date.now() - 65_000).toISOString(),
      ends_at: null,
      block_type: "focus",
      source: "manual",
      status: "in_progress",
      life_area: "personal",
      effort_category: null,
      notes: null,
      goal: null,
      tasks: [],
    },
    {
      id: "b4",
      title: "Team sync",
      starts_at: "2026-09-21T11:00:00",
      ends_at: "2026-09-21T11:30:00",
      block_type: "meeting",
      source: "manual",
      status: "missed",
      life_area: "work",
      effort_category: null,
      notes: null,
      goal: null,
      tasks: [],
    },
  ],
  gcal_events: [],
  unscheduled_tasks: [],
  guidelines: [],
  digital_wellbeing: {
    segments: [],
    focus_block_compliance: [],
    focus_summary: {
      required_focus_minutes: null,
      today_focus_minutes: 0,
      in_block_distraction_minutes: 0,
      blocks: [],
    },
  },
};

vi.mock("../../hooks/useDayPlan", () => ({
  useDayPlan: () => ({
    dayPlan,
    loading: false,
    error: null,
    refetch: vi.fn(),
  }),
}));

import { ViewActionsProvider, type ViewActions } from "../ViewActionsContext";
import { getViewComponent } from "../registry";
import "../index";
import { DayCalendarPane } from "../DayCalendarPane";

function renderPane(
  invokeAction: ViewActions["invokeAction"] = vi.fn(async () => ({
    status: "executed",
  })),
) {
  const actions: ViewActions = {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  };
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <ViewActionsProvider value={actions}>
          <DayCalendarPane
            payload={{ date: "2026-09-21" }}
            componentId="planner.dayCalendar"
            actions={getViewComponent("planner.dayCalendar")?.actions}
          />
        </ViewActionsProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
  return invokeAction;
}

describe("planner.dayCalendar Pane", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    dnd.onDragEnd = null;
    dnd.dragDisabled = {};
    createDispositionMock.mockResolvedValue({
      item: {
        ref_type: "time_block",
        ref_id: "b1",
        title: "Deep work",
        status: "cancelled",
        minutes: 120,
        disposition: null,
      },
      next_step: "",
      day_line: null,
    });
  });

  function paneBlockFor(title: string): HTMLElement {
    return screen
      .getByText(title)
      .closest('[data-testid="pane-block"]') as HTMLElement;
  }

  it("renders the day's blocks with the repeat chip", () => {
    renderPane();

    expect(screen.getByTestId("pane-day-grid")).toBeInTheDocument();
    expect(screen.getAllByTestId("pane-block")).toHaveLength(4);
    expect(screen.getByText("Deep work")).toBeInTheDocument();
    expect(screen.getByText("Morning writing")).toBeInTheDocument();
    expect(screen.getByText("↻ Mon, Wed, Fri")).toBeInTheDocument();
  });

  it("registers as a pane with the completion and focus actions", () => {
    const def = getViewComponent("planner.dayCalendar");

    expect(def?.form).toBe("pane");
    expect(def?.actions?.complete.capability).toBe("planner.complete_slot");
    expect(def?.actions?.uncomplete.capability).toBe("planner.uncomplete_slot");
    expect(def?.actions?.update_slot.capability).toBe("planner.update_slot");
    expect(def?.actions?.delete_slot.capability).toBe("planner.delete_slot");
    expect(def?.actions?.create_slot.capability).toBe("planner.create_slot");
    expect(def?.actions?.finish_focus.capability).toBe("planner.finish_focus");
  });

  it("renders a derived-missed planned block with the missed styling", () => {
    renderPane();

    const block = paneBlockFor("Deep work");
    expect(block).toHaveAttribute("data-unanswered", "true");
    expect(block.className).toMatch(/border-dashed/);
    expect(screen.getByText("Deep work").className).toMatch(/text-text-dim/);
  });

  it("completes a derived-missed block and shows the witness line", async () => {
    const invokeAction = renderPane(
      vi.fn(async () => ({
        status: "executed",
        output: { summary: "That's 1 of 4 today.", milestone: null },
      })),
    );

    fireEvent.click(
      within(paneBlockFor("Deep work")).getByRole("button", {
        name: "Mark missed as done",
      }),
    );

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "planner.dayCalendar",
        "complete",
        {
          block_id: "b1",
        },
      ),
    );
    expect(await screen.findByText("That's 1 of 4 today.")).toBeInTheDocument();
  });

  it("completes a legacy missed block from the same tick", async () => {
    const invokeAction = renderPane(
      vi.fn(async () => ({ status: "executed" })),
    );

    fireEvent.click(
      within(paneBlockFor("Team sync")).getByRole("button", {
        name: "Mark missed as done",
      }),
    );

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "planner.dayCalendar",
        "complete",
        { block_id: "b4" },
      ),
    );
  });

  it("only lets a planned block move", () => {
    renderPane();

    expect(dnd.dragDisabled["pane-block-b1"]).toBe(false);
    expect(dnd.dragDisabled["pane-block-b2"]).toBe(true);
    expect(dnd.dragDisabled["pane-block-b4"]).toBe(true);
  });

  it("reopens a done block from the grid toggle", async () => {
    const invokeAction = renderPane(
      vi.fn(async () => ({ status: "executed" })),
    );

    fireEvent.click(screen.getByRole("button", { name: "Mark as not done" }));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "planner.dayCalendar",
        "uncomplete",
        {
          block_id: "b2",
        },
      ),
    );
    expect(
      await screen.findByText("Reopened — back to planned."),
    ).toBeInTheDocument();
  });

  it("emits update_slot when a block is dragged", async () => {
    const invokeAction = renderPane();
    await waitFor(() => expect(dnd.onDragEnd).not.toBeNull());

    dnd.onDragEnd?.({
      active: {
        data: {
          current: {
            zone: "pane-block",
            block: dayPlan.scheduled_blocks[0],
          },
        },
      },
      delta: { x: 0, y: 48 },
    });

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "planner.dayCalendar",
        "update_slot",
        {
          block_id: "b1",
          starts_at: "2026-09-21T09:30:00",
          ends_at: "2026-09-21T11:30:00",
        },
      ),
    );
  });

  it("emits update_slot when a block edge is resized", async () => {
    const invokeAction = renderPane();

    const handle = screen.getAllByLabelText("Resize block end time")[0];
    fireEvent.pointerDown(handle, { pointerId: 1, clientY: 100 });
    fireEvent.pointerUp(document, { pointerId: 1, clientY: 124 });

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "planner.dayCalendar",
        "update_slot",
        { block_id: "b1", ends_at: "2026-09-21T11:15:00" },
      ),
    );
  });

  it("shows the running focus pill and ends focus", async () => {
    const invokeAction = renderPane(
      vi.fn(async () => ({ status: "executed", views: [] })),
    );

    const pill = screen.getByTestId("focus-pill");
    expect(pill).toHaveTextContent("Focusing");
    expect(pill.textContent).toMatch(/\d{2}:\d{2}/);

    fireEvent.click(screen.getByTestId("finish-focus"));

    await waitFor(() =>
      expect(invokeAction).toHaveBeenCalledWith(
        "planner.dayCalendar",
        "finish_focus",
        { block_id: "b3" },
      ),
    );
  });

  it("opens the block popover, then the cancel popover, and writes one disposition", async () => {
    const invokeAction = renderPane();

    fireEvent.click(screen.getAllByTestId("pane-block")[0]);

    const popover = await screen.findByTestId("slot-popover");
    expect(popover).toHaveTextContent("Deep work");

    fireEvent.click(screen.getByTestId("slot-cancel"));

    const cancel = await screen.findByTestId("cancel-popover");
    expect(cancel).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("cancel-submit"));

    await waitFor(() =>
      expect(createDispositionMock).toHaveBeenCalledWith({
        ref_type: "time_block",
        ref_id: "b1",
        outcome: "dropped",
        reason: undefined,
        note: undefined,
        scope: "this",
        day: "2026-09-21",
      }),
    );
    // The old delete-slot path is gone from this surface.
    expect(invokeAction).not.toHaveBeenCalledWith(
      "planner.dayCalendar",
      "delete_slot",
      expect.anything(),
    );
    await waitFor(() =>
      expect(screen.queryByTestId("cancel-popover")).not.toBeInTheDocument(),
    );
  });

  it("dismissing the cancel popover writes nothing", () => {
    renderPane();

    fireEvent.click(screen.getAllByTestId("pane-block")[0]);
    fireEvent.click(screen.getByTestId("slot-cancel"));
    expect(screen.getByTestId("cancel-popover")).toBeInTheDocument();

    fireEvent.mouseDown(document.body);

    expect(createDispositionMock).not.toHaveBeenCalled();
    expect(screen.queryByTestId("cancel-popover")).not.toBeInTheDocument();
  });
});
