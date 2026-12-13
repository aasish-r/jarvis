import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode, type ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Planner } from "../../pages/Planner";
import { todayLocalIso } from "../../lib/dates";
import {
  SlotFollowUpContext,
  useSlotFollowUpState,
} from "../../hooks/useSlotFollowUp";
import { ToastProvider } from "../../ui";
import type { DayPlan, SuggestedPlan, TimeBlockOut } from "../../types/planner";

import type { SuggestedBlockStatuses } from "../../hooks/useSuggestedPlan";
import type { SuggestedPlanLayerProps } from "../../components/SuggestedPlanLayer";

Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

const mocks = vi.hoisted(() => ({
  createSlot: vi.fn(),
  updateSlot: vi.fn(),
  completeSlot: vi.fn(),
  startFocus: vi.fn(),
  suggest: vi.fn(),
  acceptBlock: vi.fn(),
  rejectBlock: vi.fn(),
  approveAll: vi.fn(),
  rejectAll: vi.fn(),
  clearAcceptError: vi.fn(),
  updateSettings: vi.fn(),
  openTasks: [] as Array<{ id: string; title: string }>,
  dayPlanDate: "",
  dayPlan: null as unknown as {
    dayPlan: DayPlan | null;
    loading: boolean;
    error: Error | null;
    refetch: ReturnType<typeof vi.fn>;
  },
  suggested: null as unknown as {
    suggest: ReturnType<typeof vi.fn>;
    isSuggesting: boolean;
    suggestError: Error | null;
    plan: SuggestedPlan | null;
    blockStatuses: SuggestedBlockStatuses;
    acceptingBlockIndices: number[];
    isWriteInFlight: boolean;
    acceptError: string | null;
    clearAcceptError: ReturnType<typeof vi.fn>;
    acceptBlock: ReturnType<typeof vi.fn>;
    rejectBlock: ReturnType<typeof vi.fn>;
    approveAll: ReturnType<typeof vi.fn>;
    rejectAll: ReturnType<typeof vi.fn>;
  },
}));

const dnd = vi.hoisted(() => ({
  onDragEnd: null as ((event: unknown) => void) | null,
}));

const grid = vi.hoisted(() => ({
  taskMap: null as Record<string, string> | null,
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

vi.mock("../../components/TimeGrid", () => ({
  TimeGrid: ({
    scheduledBlocks,
    suggestedPlan,
    finishedBlockId,
    onFinishedEditorClosed,
    onFinishedSlotUpdate,
    highlightBlockId,
    onCompleteBlock,
  }: {
    scheduledBlocks: Array<{
      id: string;
      title: string;
      status: string;
      block_type: string;
    }>;
    suggestedPlan?: SuggestedPlanLayerProps;
    finishedBlockId?: string | null;
    onFinishedEditorClosed?: () => void;
    onFinishedSlotUpdate?: (id: string) => Promise<void>;
    highlightBlockId?: string | null;
    onCompleteBlock?: (id: string) => void;
  }) => {
    // The page hands the layer ONE slot; capture its parts so the tests still
    // assert on the wiring the mocked grid used to expose as nine props.
    grid.taskMap = suggestedPlan?.taskMap ?? null;
    const blocks = suggestedPlan?.plan?.blocks ?? [];
    const visibleSuggestedBlockCount = blocks.filter(
      (block, index) => suggestedPlan?.isBlockVisible?.(block, index) ?? true,
    ).length;
    return (
      <div
        data-testid="time-grid"
        data-scheduled={scheduledBlocks.length}
        data-suggested={blocks.length}
        data-visible-suggested={visibleSuggestedBlockCount}
        data-accepting={(suggestedPlan?.acceptingBlockIndices ?? []).join(",")}
        data-highlight={highlightBlockId ?? ""}
      >
        {scheduledBlocks.map((block) => (
          <span key={block.id}>
            {block.title}
            <button
              type="button"
              aria-label={`tick ${block.id}`}
              onClick={() => onCompleteBlock?.(block.id)}
            >
              tick
            </button>
          </span>
        ))}
        {blocks.map((_block, index) => (
          <span key={`suggested-action-${index}`}>
            <button
              type="button"
              onClick={() => suggestedPlan?.onAccept(index)}
            >
              grid accept {index}
            </button>
            <button
              type="button"
              onClick={() => suggestedPlan?.onReject(index)}
            >
              grid reject {index}
            </button>
          </span>
        ))}
        {finishedBlockId && (
          <div role="dialog" aria-label="Edit slot">
            <button
              type="button"
              onClick={() => onFinishedSlotUpdate?.(finishedBlockId)}
            >
              Save changes
            </button>
            <button type="button" onClick={onFinishedEditorClosed}>
              Close slot editor
            </button>
          </div>
        )}
      </div>
    );
  },
}));

vi.mock("../../components/SessionFeedbackForm", () => ({
  SessionFeedbackForm: ({
    mode,
    onSaved,
    onClose,
  }: {
    mode: string;
    onSaved?: () => void;
    onClose: () => void;
  }) => (
    <div role="dialog" aria-label="Focus check-in">
      <span>{mode}</span>
      <button type="button" onClick={onSaved}>
        Save check-in
      </button>
      <button type="button" onClick={onClose}>
        Close check-in
      </button>
    </div>
  ),
}));

vi.mock("../../hooks/useDayPlan", () => ({
  useDayPlan: (date: string) => {
    mocks.dayPlanDate = date;
    return mocks.dayPlan;
  },
}));

vi.mock("../../hooks/usePlannerSlots", () => ({
  usePlannerSlots: () => ({
    createSlot: mocks.createSlot,
    updateSlot: mocks.updateSlot,
    updateSlotAsync: mocks.updateSlot,
    completeSlotAsync: mocks.completeSlot,
  }),
}));

vi.mock("../../hooks/useFocusSession", () => ({
  useFocusSession: () => ({
    startFocus: mocks.startFocus,
    isStarting: false,
    startError: false,
  }),
}));

vi.mock("../../hooks/useSuggestedPlan", async (importOriginal) => {
  const actual =
    await importOriginal<typeof import("../../hooks/useSuggestedPlan")>();
  return {
    // Keep the module's pure helpers real (the page derives the bulk-bar
    // summary from them); stub only the stateful hook.
    ...actual,
    useSuggestedPlan: () => mocks.suggested,
  };
});

vi.mock("../../hooks/useSettings", () => ({
  useSettings: () => ({
    settings: { show_planner_setup: false },
    update: mocks.updateSettings,
  }),
}));

vi.mock("../../hooks/useOpenTasks", () => ({
  useOpenTasks: () => ({
    tasks: mocks.openTasks,
    loading: false,
    error: null,
  }),
}));

/**
 * Stands in for the shell and the top bar's running-focus chip: the shell
 * shares the follow-up state, and "chip finished" is what the chip does after
 * `finish_focus` succeeds.
 */
function ShellFollowUp({ children }: { children: ReactNode }) {
  const followUp = useSlotFollowUpState();
  return (
    <SlotFollowUpContext.Provider value={followUp}>
      {children}
      <button
        type="button"
        onClick={() => followUp.setFinishedBlockId("focus-running")}
      >
        chip finished
      </button>
    </SlotFollowUpContext.Provider>
  );
}

function SearchProbe() {
  return <div data-testid="search">{useLocation().search}</div>;
}

type PlannerEntry =
  | string
  | { pathname: string; search?: string; state?: unknown };

function plannerTree(route: PlannerEntry, queryClient: QueryClient) {
  return (
    <MemoryRouter initialEntries={[route]}>
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <ShellFollowUp>
            <Planner />
          </ShellFollowUp>
          <SearchProbe />
        </ToastProvider>
      </QueryClientProvider>
    </MemoryRouter>
  );
}

function renderPlanner(route: PlannerEntry = "/planner") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const view = render(plannerTree(route, queryClient));
  return {
    ...view,
    // Re-render the same tree (same query client) so Planner state/refs persist.
    refresh: () => view.rerender(plannerTree(route, queryClient)),
  };
}

const suggestedPlan: SuggestedPlan = {
  date: "2026-05-28",
  blocks: [
    {
      starts_at: "09:00",
      ends_at: "09:30",
      block_type: "focus",
      life_area: "work",
      task_ids: ["task-work"],
    },
    {
      starts_at: "11:30",
      ends_at: "12:00",
      block_type: "focus",
      life_area: "personal",
      task_ids: ["task-personal"],
    },
  ],
  skipped_tasks: [],
};

beforeEach(() => {
  mocks.createSlot.mockReset();
  mocks.updateSlot.mockReset();
  mocks.completeSlot.mockReset();
  mocks.startFocus.mockReset();
  mocks.suggest.mockReset();
  mocks.acceptBlock.mockReset();
  mocks.rejectBlock.mockReset();
  mocks.approveAll.mockReset();
  mocks.rejectAll.mockReset();
  mocks.clearAcceptError.mockReset();
  mocks.updateSettings.mockReset();
  mocks.openTasks = [];
  grid.taskMap = null;
  mocks.dayPlanDate = "";
  dnd.onDragEnd = null;

  mocks.dayPlan = {
    dayPlan: {
      date: "2026-05-28",
      scheduled_blocks: [
        {
          id: "block-work",
          title: "Work focus",
          starts_at: "2026-05-28T09:00:00",
          ends_at: "2026-05-28T10:00:00",
          block_type: "focus",
          source: "manual",
          status: "planned",
          life_area: "work",
          effort_category: "deep_work",
          notes: null,
          tasks: [],
        },
        {
          id: "block-personal",
          title: "Personal errand",
          starts_at: "2026-05-28T11:00:00",
          ends_at: "2026-05-28T11:30:00",
          block_type: "meeting",
          source: "manual",
          status: "planned",
          life_area: "personal",
          effort_category: "errand",
          notes: null,
          tasks: [],
        },
      ],
      gcal_events: [],
      unscheduled_tasks: [
        {
          id: "task-work",
          title: "Work task",
          priority: 1,
          effort_category: "deep_work",
          goal_id: null,
          due_date: null,
          estimated_minutes: 45,
          completed_at: null,
          life_area: "work",
        },
        {
          id: "task-personal",
          title: "Personal task",
          priority: 2,
          effort_category: "errand",
          goal_id: null,
          due_date: null,
          estimated_minutes: 20,
          completed_at: null,
          life_area: "personal",
        },
      ],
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
    },
    loading: false,
    error: null,
    refetch: vi.fn(),
  };

  mocks.suggested = {
    suggest: mocks.suggest,
    isSuggesting: false,
    suggestError: null,
    plan: null,
    blockStatuses: {},
    acceptingBlockIndices: [],
    isWriteInFlight: false,
    acceptError: null,
    clearAcceptError: mocks.clearAcceptError,
    acceptBlock: mocks.acceptBlock,
    rejectBlock: mocks.rejectBlock,
    approveAll: mocks.approveAll,
    rejectAll: mocks.rejectAll,
  };
});

function handoffRoute() {
  return {
    pathname: "/planner",
    search: "?from=board",
    state: { taskIds: ["task-personal", "task-work"], date: "2026-05-28" },
  } as const;
}

function showSuggestedPlan() {
  mocks.suggested.plan = suggestedPlan;
  mocks.suggested.blockStatuses = { 0: "pending", 1: "pending" };
}

describe("Planner", () => {
  it("opens the finished session's details, then the optional check-in after saving, once the chip finishes it", async () => {
    const completedFocus: TimeBlockOut = {
      id: "focus-running",
      title: "Focus session",
      starts_at: `${todayLocalIso()}T09:00:00`,
      ends_at: `${todayLocalIso()}T09:30:00`,
      block_type: "focus",
      source: "manual",
      status: "done",
      life_area: "personal",
      effort_category: null,
      notes: null,
      tasks: [],
    };
    mocks.dayPlan.dayPlan?.scheduled_blocks.push({
      ...completedFocus,
      status: "in_progress",
      ends_at: null,
    });
    mocks.updateSlot.mockResolvedValue(undefined);

    renderPlanner();

    // The page body carries no Finish of its own.
    expect(
      screen.queryByRole("button", { name: /^End focus/ }),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "chip finished" }));
    expect(
      await screen.findByRole("dialog", { name: "Edit slot" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(
      await screen.findByRole("dialog", { name: "Focus check-in" }),
    ).toHaveTextContent("focus_checkin");
  });

  it("ticking a planned focus block completes it and opens the skippable check-in", async () => {
    const focusBlock: TimeBlockOut = {
      id: "block-focus",
      title: "Focus session",
      starts_at: `${todayLocalIso()}T09:00:00`,
      ends_at: `${todayLocalIso()}T09:30:00`,
      block_type: "focus",
      source: "manual",
      status: "planned",
      life_area: "personal",
      effort_category: null,
      notes: null,
      tasks: [],
    };
    mocks.dayPlan.dayPlan?.scheduled_blocks.push(focusBlock);
    mocks.completeSlot.mockResolvedValue({
      slot: { ...focusBlock, status: "done" },
      summary: "That's 1 of 2 today.",
      done_today: 1,
      planned_today: 2,
      milestone: null,
    });

    renderPlanner();

    fireEvent.click(screen.getByRole("button", { name: "tick block-focus" }));

    expect(mocks.completeSlot).toHaveBeenCalledWith("block-focus");
    expect(
      await screen.findByRole("dialog", { name: "Focus check-in" }),
    ).toHaveTextContent("focus_checkin");

    // Skipping the optional check-in does not undo the completion.
    fireEvent.click(screen.getByRole("button", { name: "Close check-in" }));
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "Focus check-in" }),
      ).not.toBeInTheDocument(),
    );
    expect(mocks.updateSlot).not.toHaveBeenCalled();
  });

  it("closing finished details or its check-in does not remove the completed block", async () => {
    const completedFocus: TimeBlockOut = {
      id: "focus-running",
      title: "Focus session",
      starts_at: `${todayLocalIso()}T09:00:00`,
      ends_at: `${todayLocalIso()}T09:30:00`,
      block_type: "focus",
      source: "manual",
      status: "done",
      life_area: "personal",
      effort_category: null,
      notes: null,
      tasks: [],
    };
    mocks.dayPlan.dayPlan?.scheduled_blocks.push({
      ...completedFocus,
      status: "in_progress",
      ends_at: null,
    });

    renderPlanner();
    fireEvent.click(screen.getByRole("button", { name: "chip finished" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Close slot editor" }),
    );

    expect(
      screen.queryByRole("dialog", { name: "Edit slot" }),
    ).not.toBeInTheDocument();
    expect(screen.getByTestId("time-grid")).toHaveTextContent("Focus session");
  });

  it("serves a ?action=checkin deep link from the one check-in shell and settles it", async () => {
    renderPlanner("/planner?date=2026-05-28&slot_id=block-work&action=checkin");

    expect(
      await screen.findByRole("dialog", { name: "Focus check-in" }),
    ).toHaveTextContent("focus_checkin");

    fireEvent.click(screen.getByRole("button", { name: "Save check-in" }));

    // Saving reports through the shared toast and clears the URL action.
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Focus check-in saved.",
    );
    await waitFor(() =>
      expect(screen.getByTestId("search")).not.toHaveTextContent("action"),
    );
    expect(
      screen.queryByRole("dialog", { name: "Focus check-in" }),
    ).not.toBeInTheDocument();
  });

  it("starts focus from the header and hides it for a recovered running block", () => {
    const { unmount } = renderPlanner();

    fireEvent.click(screen.getByRole("button", { name: "Start focus" }));
    expect(mocks.startFocus).toHaveBeenCalledTimes(1);

    unmount();

    mocks.dayPlan.dayPlan?.scheduled_blocks.push({
      id: "focus-running",
      title: "Focus session",
      starts_at: `${todayLocalIso()}T09:00:00Z`,
      ends_at: null,
      block_type: "focus",
      source: "manual",
      status: "in_progress",
      life_area: "personal",
      effort_category: null,
      notes: null,
      tasks: [],
    });
    renderPlanner();

    expect(screen.queryByRole("button", { name: "Start focus" })).toBeNull();
  });

  it("hydrates the selected day from the URL", () => {
    renderPlanner("/planner?date=2026-05-28");

    expect(mocks.dayPlanDate).toBe("2026-05-28");
  });

  it("filters scheduled blocks and suggested blocks by life area", () => {
    showSuggestedPlan();
    renderPlanner();

    expect(screen.getByTestId("time-grid")).toHaveAttribute(
      "data-scheduled",
      "2",
    );
    expect(screen.getByTestId("time-grid")).toHaveAttribute(
      "data-visible-suggested",
      "2",
    );
    fireEvent.click(screen.getByRole("button", { name: "Work" }));

    expect(screen.getByTestId("time-grid")).toHaveAttribute(
      "data-scheduled",
      "1",
    );
    expect(screen.getByTestId("time-grid")).toHaveAttribute(
      "data-visible-suggested",
      "1",
    );
    expect(screen.getByTestId("time-grid")).toHaveTextContent("Work focus");
    expect(screen.getByTestId("time-grid")).not.toHaveTextContent(
      "Personal errand",
    );
  });

  it("shows no task rail, planner rail or distraction overlay beside the grid", () => {
    renderPlanner("/planner?date=2026-05-28");

    expect(screen.getByTestId("time-grid")).toBeInTheDocument();
    expect(screen.queryByText("Upcoming")).not.toBeInTheDocument();
    expect(screen.queryByText("Focus today")).not.toBeInTheDocument();
    expect(screen.queryByText("Guidelines")).not.toBeInTheDocument();
  });

  it("has no batch day-close card anywhere on the Planner", () => {
    renderPlanner("/planner?date=2026-05-28");

    expect(screen.queryByTestId("day-close")).toBeNull();
  });

  it("highlights the block from a ?action=resolve deep link instead of opening a sheet", async () => {
    renderPlanner("/planner?date=2026-05-28&slot_id=block-work&action=resolve");

    await waitFor(() =>
      expect(screen.getByTestId("time-grid")).toHaveAttribute(
        "data-highlight",
        "block-work",
      ),
    );
    // The block's own controls are the resolution: no sheet opens.
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByTestId("search")).toHaveTextContent("?date=2026-05-28");
    expect(screen.getByTestId("search")).not.toHaveTextContent("slot_id");
    expect(screen.getByTestId("search")).not.toHaveTextContent("action");
  });

  it("refuses a deep link whose slot is not on the selected day", async () => {
    renderPlanner("/planner?date=2026-05-28&slot_id=missing&action=resolve");

    expect(
      await screen.findByText("This slot is no longer available."),
    ).toBeInTheDocument();
    expect(screen.getByTestId("time-grid")).toHaveAttribute(
      "data-highlight",
      "",
    );
  });

  it("highlights a check-in deep link the same way", async () => {
    // #209 emits the same `action=resolve` link for every focus check-in; the
    // handler must not care which block produced it.
    mocks.dayPlan.dayPlan?.scheduled_blocks.push({
      id: "block-task",
      title: "Inbox zero",
      starts_at: "2026-05-28T13:00:00",
      ends_at: "2026-05-28T14:00:00",
      block_type: "focus",
      source: "manual",
      status: "planned",
      life_area: "work",
      effort_category: "admin",
      notes: null,
      tasks: [],
    });

    renderPlanner("/planner?date=2026-05-28&slot_id=block-task&action=resolve");

    await waitFor(() =>
      expect(screen.getByTestId("time-grid")).toHaveAttribute(
        "data-highlight",
        "block-task",
      ),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByTestId("search")).toHaveTextContent("?date=2026-05-28");
    expect(screen.getByTestId("search")).not.toHaveTextContent("action");
  });

  it("owns drag-and-drop in the Workspace and creates a slot on drop", async () => {
    renderPlanner();
    const today = todayLocalIso();

    await waitFor(() => expect(dnd.onDragEnd).not.toBeNull());

    dnd.onDragEnd?.({
      active: {
        data: {
          current: {
            type: "backlog",
            task: {
              id: "task-work",
              estimated_minutes: 45,
              effort_category: "deep_work",
              life_area: "work",
            },
          },
        },
      },
      over: {
        data: {
          current: {
            zone: "grid-slot",
            startsAt: "09:00",
          },
        },
      },
    });

    expect(mocks.createSlot).toHaveBeenCalledWith(
      expect.objectContaining({
        task_ids: ["task-work"],
        life_area: "work",
        starts_at: `${today}T09:00:00`,
        ends_at: `${today}T09:45:00`,
      }),
    );
  });

  it("asks for one suggestion from the board handoff with its ordered task ids", async () => {
    renderPlanner(handoffRoute());

    await waitFor(() =>
      expect(mocks.suggest).toHaveBeenCalledWith([
        "task-personal",
        "task-work",
      ]),
    );
    await waitFor(() => expect(mocks.suggest).toHaveBeenCalledTimes(1));
  });

  it("says so instead of a silent no-op when the board handoff has no TODAY ids", async () => {
    renderPlanner("/planner?from=board");

    await waitFor(() => expect(mocks.dayPlanDate).toBe(todayLocalIso()));
    expect(mocks.suggest).not.toHaveBeenCalled();
    expect(await screen.findByTestId("board-empty-note")).toHaveTextContent(
      "Nothing on today's board to place.",
    );
    expect(screen.queryByTestId("board-proposal-note")).toBeNull();
    expect(screen.queryByTestId("bulk-approve-bar")).toBeNull();
  });

  it("leaves a plain /planner load unchanged", async () => {
    renderPlanner();

    await waitFor(() => expect(mocks.dayPlanDate).toBe(todayLocalIso()));
    expect(mocks.suggest).not.toHaveBeenCalled();
    expect(screen.queryByTestId("board-proposal-note")).toBeNull();
    expect(screen.queryByTestId("board-empty-note")).toBeNull();
  });

  it("keeps the board handoff as pending ghost blocks and places nothing", async () => {
    const view = renderPlanner(handoffRoute());
    await waitFor(() => expect(mocks.suggest).toHaveBeenCalledTimes(1));

    // The suggestion arrives from the (mocked) hook.
    showSuggestedPlan();
    view.refresh();

    expect(await screen.findByTestId("board-proposal-note")).toHaveTextContent(
      "From your board — review the suggested plan. Nothing is placed until you accept.",
    );
    expect(screen.getByTestId("time-grid")).toHaveAttribute(
      "data-suggested",
      "2",
    );
    expect(mocks.approveAll).not.toHaveBeenCalled();
    expect(mocks.acceptBlock).not.toHaveBeenCalled();
    expect(mocks.createSlot).not.toHaveBeenCalled();

    // A re-render neither re-suggests nor places anything.
    view.refresh();
    expect(mocks.suggest).toHaveBeenCalledTimes(1);
    expect(mocks.createSlot).not.toHaveBeenCalled();
  });

  it("resolves ghost-block titles from the board's task ids", async () => {
    // The board's TODAY tasks are not in the day plan's owed rail, so the
    // suggestion's task ids only resolve through the shared open-task read.
    mocks.openTasks = [
      { id: "task-personal", title: "Call the dentist" },
      { id: "task-work", title: "Finish the Q3 budget review" },
    ];
    showSuggestedPlan();
    renderPlanner(handoffRoute());
    await waitFor(() => expect(mocks.suggest).toHaveBeenCalledTimes(1));

    expect(grid.taskMap).toMatchObject({
      "task-personal": "Call the dentist",
      "task-work": "Finish the Q3 budget review",
    });
  });

  it("wires grid accept/reject and bulk approve/reject to the suggestion", async () => {
    showSuggestedPlan();
    renderPlanner(handoffRoute());
    await waitFor(() => expect(mocks.suggest).toHaveBeenCalledTimes(1));

    fireEvent.click(
      await screen.findByRole("button", { name: "grid accept 0" }),
    );
    expect(mocks.acceptBlock).toHaveBeenCalledWith(0);

    fireEvent.click(screen.getByRole("button", { name: "grid reject 1" }));
    expect(mocks.rejectBlock).toHaveBeenCalledWith(1);

    fireEvent.click(screen.getByRole("button", { name: "Approve All" }));
    expect(mocks.approveAll).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Reject All" }));
    expect(mocks.rejectAll).toHaveBeenCalledTimes(1);
  });

  it("shows an accept failure and keeps the block pending instead of a false ✓", async () => {
    showSuggestedPlan();
    mocks.suggested.acceptError =
      "Couldn't place that block — nothing was booked. Try again.";
    renderPlanner(handoffRoute());
    await waitFor(() => expect(mocks.suggest).toHaveBeenCalledTimes(1));

    expect(await screen.findByTestId("accept-error")).toHaveTextContent(
      "Couldn't place that block",
    );
    // Still pending, so the bulk bar (and the retry path) remain available.
    expect(screen.getByTestId("bulk-approve-bar")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(mocks.clearAcceptError).toHaveBeenCalledTimes(1);
  });

  it("disables Approve All and locks the per-block controls while a write is in flight", async () => {
    showSuggestedPlan();
    mocks.suggested.isWriteInFlight = true;
    mocks.suggested.acceptingBlockIndices = [0];
    renderPlanner(handoffRoute());
    await waitFor(() => expect(mocks.suggest).toHaveBeenCalledTimes(1));

    expect(screen.getByRole("button", { name: "Approve All" })).toBeDisabled();
    expect(screen.getByTestId("time-grid")).toHaveAttribute(
      "data-accepting",
      "0",
    );
    // The grid's per-block controls receive the in-flight flag.
    expect(mocks.acceptBlock).not.toHaveBeenCalled();
  });

  it("shows a quiet line for tasks that did not fit today", async () => {
    mocks.suggested.plan = {
      ...suggestedPlan,
      skipped_tasks: [
        { task_id: "task-personal", reasoning: "No room left today." },
      ],
    };
    mocks.suggested.blockStatuses = { 0: "pending", 1: "pending" };
    renderPlanner(handoffRoute());
    await waitFor(() => expect(mocks.suggest).toHaveBeenCalledTimes(1));

    expect(await screen.findByTestId("suggest-skipped-note")).toHaveTextContent(
      "1 task didn't fit today — still on your board.",
    );
  });

  it("shows a retryable error line when the suggestion fails", async () => {
    mocks.suggested.suggestError = new Error("offline");
    renderPlanner(handoffRoute());
    await waitFor(() => expect(mocks.suggest).toHaveBeenCalledTimes(1));

    expect(await screen.findByTestId("suggest-error")).toHaveTextContent(
      "Couldn't build a suggestion from your board. Nothing was placed.",
    );

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(mocks.suggest).toHaveBeenCalledTimes(2);
    expect(mocks.suggest).toHaveBeenLastCalledWith([
      "task-personal",
      "task-work",
    ]);
    expect(screen.getByTestId("time-grid")).toHaveAttribute(
      "data-suggested",
      "0",
    );
  });

  it("removes every Plan-my-day and AI affordance", async () => {
    showSuggestedPlan();
    renderPlanner(handoffRoute());
    await waitFor(() => expect(mocks.suggest).toHaveBeenCalledTimes(1));

    expect(screen.queryByRole("button", { name: /plan my day/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /replan/i })).toBeNull();
    expect(screen.queryByText(/proposed by jarvis/i)).toBeNull();
    expect(screen.queryByText(/planning your day/i)).toBeNull();
    expect(screen.queryByText(/day strategy/i)).toBeNull();
    expect(screen.queryByText(/schedule reasoning/i)).toBeNull();
    expect(screen.queryByText(/jarvis needs your call/i)).toBeNull();
    expect(screen.queryByTestId("day-plan-view")).toBeNull();
  });

  it("suggests once and never places under StrictMode double effects", async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <StrictMode>
        {plannerTree(
          {
            pathname: "/planner",
            search: "?from=board",
            state: { taskIds: ["task-work"], date: "2026-05-28" },
          },
          queryClient,
        )}
      </StrictMode>,
    );

    await waitFor(() =>
      expect(mocks.suggest).toHaveBeenCalledWith(["task-work"]),
    );
    expect(mocks.suggest).toHaveBeenCalledTimes(1);
    expect(mocks.createSlot).not.toHaveBeenCalled();
  });
});
