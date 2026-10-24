import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode, type ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Planner } from "../../pages/Planner";
import { todayLocalIso } from "../../lib/dates";
import { proposalStore } from "../../stores/proposalStore";
import type {
  AiPlanResponse,
  DayPlan,
  TimeBlockOut,
} from "../../types/planner";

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
  deleteSlot: vi.fn(),
  startFocus: vi.fn(),
  finishFocus: vi.fn(),
  generate: vi.fn(),
  acceptBlock: vi.fn(),
  rejectBlock: vi.fn(),
  approveAll: vi.fn(),
  rejectAll: vi.fn(),
  updateSettings: vi.fn(),
  dayPlanDate: "",
  dayPlan: null as unknown as {
    dayPlan: DayPlan | null;
    loading: boolean;
    error: Error | null;
    refetch: ReturnType<typeof vi.fn>;
  },
  aiPlan: null as unknown as {
    proposal: AiPlanResponse["proposal"];
    blockStatuses: Record<string, string>;
    generate: ReturnType<typeof vi.fn>;
    isGenerating: boolean;
    generateError: Error | null;
    generateResult: AiPlanResponse | null;
    acceptBlock: ReturnType<typeof vi.fn>;
    rejectBlock: ReturnType<typeof vi.fn>;
    approveAll: ReturnType<typeof vi.fn>;
    rejectAll: ReturnType<typeof vi.fn>;
  },
}));

const dnd = vi.hoisted(() => ({
  onDragEnd: null as ((event: unknown) => void) | null,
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

vi.mock("../../components/TaskRail", () => ({
  TaskRail: ({
    unscheduledTasks,
  }: {
    unscheduledTasks: Array<{ title: string }>;
  }) => (
    <div data-testid="task-rail">
      {unscheduledTasks.map((task) => `rail:${task.title}`).join(" | ")}
    </div>
  ),
}));

vi.mock("../../components/TimeGrid", () => ({
  TimeGrid: ({
    scheduledBlocks,
    proposedBlocks,
    visibleProposedBlockIndices,
    finishedBlockId,
    onFinishedEditorClosed,
    onFinishedSlotUpdate,
  }: {
    scheduledBlocks: Array<{
      id: string;
      title: string;
      status: string;
      block_type: string;
    }>;
    proposedBlocks?: Array<unknown>;
    visibleProposedBlockIndices?: number[];
    finishedBlockId?: string | null;
    onFinishedEditorClosed?: () => void;
    onFinishedSlotUpdate?: (id: string) => Promise<void>;
  }) => (
    <div
      data-testid="time-grid"
      data-scheduled={scheduledBlocks.length}
      data-proposed={proposedBlocks?.length ?? 0}
      data-visible-proposed={
        visibleProposedBlockIndices?.length ?? proposedBlocks?.length ?? 0
      }
    >
      {scheduledBlocks.map((block) => (
        <span key={block.id}>{block.title}</span>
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
  ),
}));

vi.mock("../../components/SessionFeedbackForm", () => ({
  SessionFeedbackForm: ({
    mode,
    onClose,
  }: {
    mode: string;
    onClose: () => void;
  }) => (
    <div role="dialog" aria-label="Focus check-in">
      <span>{mode}</span>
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
    deleteSlot: mocks.deleteSlot,
  }),
}));

vi.mock("../../hooks/useFocusSession", () => ({
  useFocusSession: () => ({
    startFocus: mocks.startFocus,
    finishFocus: mocks.finishFocus,
    isStarting: false,
    isFinishing: false,
    startError: false,
    finishError: false,
  }),
}));

vi.mock("../../hooks/useAiPlan", () => ({
  useAiPlan: () => mocks.aiPlan,
}));

vi.mock("../../hooks/useSettings", () => ({
  useSettings: () => ({
    settings: { show_planner_setup: false },
    update: mocks.updateSettings,
  }),
}));

vi.mock("../../hooks/useAuth", () => ({
  useAuth: () => ({ user: { id: "user-1" } }),
}));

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
        <Planner />
        <SearchProbe />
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

beforeEach(() => {
  mocks.createSlot.mockReset();
  mocks.updateSlot.mockReset();
  mocks.deleteSlot.mockReset();
  mocks.startFocus.mockReset();
  mocks.finishFocus.mockReset();
  mocks.generate.mockReset();
  mocks.acceptBlock.mockReset();
  mocks.rejectBlock.mockReset();
  mocks.approveAll.mockReset();
  mocks.rejectAll.mockReset();
  mocks.updateSettings.mockReset();
  mocks.dayPlanDate = "";
  dnd.onDragEnd = null;
  proposalStore.clear();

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
          block_type: "personal",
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
    },
    loading: false,
    error: null,
    refetch: vi.fn(),
  };

  mocks.aiPlan = {
    proposal: {
      blocks: [
        {
          starts_at: "09:00",
          ends_at: "09:30",
          block_type: "task",
          effort_category: "deep_work",
          life_area: "work",
          task_ids: ["task-work"],
          reasoning: "Keep the work block together.",
          is_existing_move: false,
        },
        {
          starts_at: "11:30",
          ends_at: "12:00",
          block_type: "task",
          effort_category: "errand",
          life_area: "personal",
          task_ids: ["task-personal"],
          reasoning: "Handle the personal item while the block is free.",
          is_existing_move: false,
        },
      ],
      skipped_tasks: [],
      plan_summary: "Two clean blocks.",
    },
    blockStatuses: {},
    generate: mocks.generate,
    isGenerating: false,
    generateError: null,
    generateResult: null,
    acceptBlock: mocks.acceptBlock,
    rejectBlock: mocks.rejectBlock,
    approveAll: mocks.approveAll,
    rejectAll: mocks.rejectAll,
  };
});

describe("Planner", () => {
  it("finishes focus, opens its details, then opens the optional check-in after saving", async () => {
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
    mocks.finishFocus.mockImplementation((_id, options) =>
      options.onSuccess(completedFocus),
    );
    mocks.updateSlot.mockResolvedValue(undefined);

    renderPlanner();

    fireEvent.click(screen.getByRole("button", { name: "End focus" }));
    expect(mocks.finishFocus).toHaveBeenCalledWith(
      "focus-running",
      expect.any(Object),
    );
    expect(
      await screen.findByRole("dialog", { name: "Edit slot" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(
      await screen.findByRole("dialog", { name: "Focus check-in" }),
    ).toHaveTextContent("focus_checkin");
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
    mocks.finishFocus.mockImplementation((_id, options) =>
      options.onSuccess(completedFocus),
    );

    renderPlanner();
    fireEvent.click(screen.getByRole("button", { name: "End focus" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Close slot editor" }),
    );

    expect(mocks.deleteSlot).not.toHaveBeenCalled();
    expect(mocks.dayPlan.refetch).toHaveBeenCalled();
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

  it("filters scheduled blocks, proposed blocks, and the task rail by life area", () => {
    renderPlanner();

    expect(screen.getByTestId("time-grid")).toHaveAttribute(
      "data-scheduled",
      "2",
    );
    expect(screen.getByTestId("time-grid")).toHaveAttribute(
      "data-visible-proposed",
      "2",
    );
    expect(screen.getByTestId("task-rail")).toHaveTextContent("rail:Work task");
    expect(screen.getByTestId("task-rail")).toHaveTextContent(
      "rail:Personal task",
    );
    expect(screen.getByText("Work task")).toBeInTheDocument();
    expect(screen.getByText("Personal task")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Work" }));

    expect(screen.getByTestId("time-grid")).toHaveAttribute(
      "data-scheduled",
      "1",
    );
    expect(screen.getByTestId("time-grid")).toHaveAttribute(
      "data-visible-proposed",
      "1",
    );
    expect(screen.getByTestId("task-rail")).toHaveTextContent("rail:Work task");
    expect(screen.getByTestId("task-rail")).not.toHaveTextContent(
      "rail:Personal task",
    );
    expect(screen.getByText("Work task")).toBeInTheDocument();
    expect(screen.queryByText("Personal task")).not.toBeInTheDocument();
  });

  it("composes the registered planner.dayPlan Pane in the Workspace", () => {
    renderPlanner();

    expect(screen.getByTestId("workspace-dnd")).toBeInTheDocument();
    expect(screen.getByTestId("day-plan-view")).toHaveTextContent(
      "Two clean blocks.",
    );
    expect(screen.getByTestId("day-plan-view")).toHaveTextContent("Work task");
  });

  it("has no batch day-close card anywhere on the Planner", () => {
    renderPlanner("/planner?date=2026-05-28");

    expect(screen.queryByTestId("day-close")).toBeNull();
  });

  it("opens the resolution sheet from a ?action=resolve deep link and clears the query", async () => {
    renderPlanner("/planner?date=2026-05-28&slot_id=block-work&action=resolve");

    expect(
      await screen.findByRole("dialog", { name: "Work focus" }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("search")).toHaveTextContent("?date=2026-05-28");
    expect(screen.getByTestId("search")).not.toHaveTextContent("slot_id");
    expect(screen.getByTestId("search")).not.toHaveTextContent("action");
  });

  it("refuses a deep link whose slot is not on the selected day", async () => {
    renderPlanner("/planner?date=2026-05-28&slot_id=missing&action=resolve");

    expect(
      await screen.findByText("This slot is no longer available."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: /Work focus/ })).toBeNull();
  });

  it("opens the resolution sheet for a task-block check-in deep link", async () => {
    // #209 emits the same `action=resolve` link for task blocks; the handler
    // must not care which check-in kind produced it.
    mocks.dayPlan.dayPlan?.scheduled_blocks.push({
      id: "block-task",
      title: "Inbox zero",
      starts_at: "2026-05-28T13:00:00",
      ends_at: "2026-05-28T14:00:00",
      block_type: "task",
      source: "manual",
      status: "planned",
      life_area: "work",
      effort_category: "admin",
      notes: null,
      tasks: [],
    });

    renderPlanner("/planner?date=2026-05-28&slot_id=block-task&action=resolve");

    expect(
      await screen.findByRole("dialog", { name: "Inbox zero" }),
    ).toBeInTheDocument();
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

  it("auto-generates once from the board handoff with its ordered task ids", async () => {
    renderPlanner({
      pathname: "/planner",
      search: "?from=board",
      state: { taskIds: ["task-personal", "task-work"], date: "2026-05-28" },
    });

    await waitFor(() =>
      expect(mocks.generate).toHaveBeenCalledWith(undefined, [
        "task-personal",
        "task-work",
      ]),
    );
    await waitFor(() => expect(mocks.generate).toHaveBeenCalledTimes(1));
  });

  it("does not auto-generate for ?from=board without route state", async () => {
    renderPlanner("/planner?from=board");

    await waitFor(() => expect(mocks.dayPlanDate).toBe(todayLocalIso()));
    expect(mocks.generate).not.toHaveBeenCalled();
  });

  it("leaves a plain /planner load unchanged", async () => {
    renderPlanner();

    await waitFor(() => expect(mocks.dayPlanDate).toBe(todayLocalIso()));
    expect(mocks.generate).not.toHaveBeenCalled();
  });

  it("keeps the board handoff as a pending proposal and creates no slots", async () => {
    const view = renderPlanner({
      pathname: "/planner",
      search: "?from=board",
      state: { taskIds: ["task-personal", "task-work"], date: "2026-05-28" },
    });
    await waitFor(() => expect(mocks.generate).toHaveBeenCalledTimes(1));
    expect(mocks.generate).toHaveBeenCalledWith(undefined, [
      "task-personal",
      "task-work",
    ]);

    // The proposal arrives from the (mocked) generate mutation.
    mocks.aiPlan.generateResult = {
      error: false,
      proposal: mocks.aiPlan.proposal!,
      attempts: 1,
    };
    view.refresh();

    expect(await screen.findByTestId("board-proposal-note")).toHaveTextContent(
      "From your board — review the suggested plan. Nothing is placed until you accept.",
    );
    // Ghosted suggestions are on the grid, and nothing was committed.
    expect(screen.getByTestId("time-grid").getAttribute("data-proposed")).toBe(
      "2",
    );
    expect(mocks.approveAll).not.toHaveBeenCalled();
    expect(mocks.createSlot).not.toHaveBeenCalled();

    // A re-render neither re-generates nor places anything.
    view.refresh();
    expect(mocks.generate).toHaveBeenCalledTimes(1);
    expect(mocks.approveAll).not.toHaveBeenCalled();
    expect(mocks.createSlot).not.toHaveBeenCalled();
  });

  it("keeps a plain Planner load proposal-only", async () => {
    mocks.aiPlan.generateResult = {
      error: false,
      proposal: mocks.aiPlan.proposal!,
      attempts: 1,
    };
    renderPlanner();

    await waitFor(() => expect(mocks.dayPlanDate).toBe(todayLocalIso()));
    expect(mocks.approveAll).not.toHaveBeenCalled();
    expect(mocks.createSlot).not.toHaveBeenCalled();
    expect(screen.queryByTestId("board-proposal-note")).not.toBeInTheDocument();
  });

  it("keeps the journal handoff proposal-only", async () => {
    mocks.aiPlan.generateResult = {
      error: false,
      proposal: mocks.aiPlan.proposal!,
      attempts: 1,
    };
    renderPlanner("/planner?from=journal");

    await waitFor(() => expect(mocks.generate).toHaveBeenCalledTimes(1));
    expect(mocks.approveAll).not.toHaveBeenCalled();
    expect(mocks.createSlot).not.toHaveBeenCalled();
    expect(screen.queryByTestId("board-proposal-note")).not.toBeInTheDocument();
  });

  it("waits through the tradeoff question and still only proposes", async () => {
    const view = renderPlanner({
      pathname: "/planner",
      search: "?from=board",
      state: { taskIds: ["task-personal", "task-work"], date: "2026-05-28" },
    });
    await waitFor(() => expect(mocks.generate).toHaveBeenCalledTimes(1));

    // The planner asks a tradeoff question instead of proposing.
    mocks.aiPlan.generateResult = {
      error: false,
      question: {
        id: "q1",
        prompt: "Which matters more?",
        choices: [{ id: "protect-writing", label: "Protect the writing" }],
      },
      attempts: 1,
    };
    mocks.aiPlan.proposal = undefined;
    view.refresh();
    expect(mocks.approveAll).not.toHaveBeenCalled();

    // Answering re-runs the planner with the board's ordered ids.
    fireEvent.click(
      await screen.findByRole("button", { name: "Protect the writing" }),
    );
    expect(mocks.generate).toHaveBeenLastCalledWith("protect-writing", [
      "task-personal",
      "task-work",
    ]);

    mocks.aiPlan.generateResult = {
      error: false,
      proposal: mocks.aiPlan.proposal ?? {
        blocks: [
          {
            starts_at: "09:00",
            ends_at: "09:30",
            block_type: "task",
            effort_category: "deep_work",
            life_area: "work",
            task_ids: ["task-work"],
            reasoning: "Keep the work block together.",
            is_existing_move: false,
          },
        ],
        skipped_tasks: [],
        plan_summary: "One clean block.",
      },
      attempts: 2,
    };
    mocks.aiPlan.proposal = mocks.aiPlan.generateResult.proposal;
    view.refresh();

    expect(
      await screen.findByTestId("board-proposal-note"),
    ).toBeInTheDocument();
    expect(mocks.approveAll).not.toHaveBeenCalled();
    expect(mocks.createSlot).not.toHaveBeenCalled();
  });

  it("generates once and never places under StrictMode double effects", async () => {
    mocks.aiPlan.generateResult = {
      error: false,
      proposal: mocks.aiPlan.proposal!,
      attempts: 1,
    };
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

    expect(
      await screen.findByTestId("board-proposal-note"),
    ).toBeInTheDocument();
    expect(mocks.generate).toHaveBeenCalledTimes(1);
    expect(mocks.approveAll).not.toHaveBeenCalled();
    expect(mocks.createSlot).not.toHaveBeenCalled();
  });
});
