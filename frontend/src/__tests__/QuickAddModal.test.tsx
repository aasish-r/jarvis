import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { GoalResponse } from "../types/goals";
import type {
  ParsedTaskResponse,
  SimilarTaskSummary,
  TaskResponse,
} from "../types/tasks";

vi.mock("../api/tasks", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/tasks")>();
  return {
    ...actual,
    parseTask: vi.fn(),
    createTask: vi.fn(),
  };
});

vi.mock("../hooks/useGoals", () => ({
  useGoals: vi.fn(),
}));

vi.mock("../api/finance");

import { createTask, parseTask } from "../api/tasks";
import { putTaskBudget } from "../api/finance";
import { useGoals } from "../hooks/useGoals";
import { QuickAddModal } from "../components/QuickAddModal";
import type { FinanceTaskBudget } from "../types/finance";

function makeGoal(overrides: Partial<GoalResponse> = {}): GoalResponse {
  return {
    id: "g-" + Math.random().toString(36).slice(2),
    name: "Goal",
    description: null,
    why: "",
    category: null,
    life_area: "personal",
    target_value: null,
    current_value: null,
    unit: null,
    deadline: null,
    status: "active",
    created_at: "2026-05-01T00:00:00Z",
    updated_at: "2026-05-01T00:00:00Z",
    ...overrides,
  };
}

function makeParsed(
  overrides: Partial<ParsedTaskResponse> = {},
): ParsedTaskResponse {
  return {
    title: "Call amma",
    description: null,
    priority: 3,
    due_date: null,
    scheduled_date: null,
    scheduled_time: null,
    estimated_minutes: null,
    effort_level: null,
    effort_category: null,
    goal_id: null,
    ai_reasoning: null,
    ...overrides,
  };
}

interface RenderModalOptions {
  onOpenTask?: (taskId: string) => void | Promise<void>;
  mode?: "task" | "habit";
  initialGoalId?: string | null;
}

function renderModal({
  onOpenTask,
  mode,
  initialGoalId,
}: RenderModalOptions = {}) {
  const onClose = vi.fn();
  const onCreated = vi.fn();
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const utils = render(
    <QueryClientProvider client={client}>
      <QuickAddModal
        onClose={onClose}
        onCreated={onCreated}
        onOpenTask={onOpenTask}
        mode={mode}
        initialGoalId={initialGoalId}
      />
    </QueryClientProvider>,
  );
  return { ...utils, onClose, onCreated };
}

function makeTask(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return {
    id: "task-1",
    user_id: "u1",
    reference_number: 1000,
    title: "Workout",
    description: null,
    priority: 3,
    status: "scheduled",
    due_date: null,
    goal_id: null,
    life_area: "personal",
    source_id: null,
    ai_reasoning: null,
    estimated_minutes: null,
    effort_level: null,
    effort_category: null,
    scheduled_date: null,
    scheduled_time: null,
    completed_at: null,
    deferred_count: 0,
    comment_count: 0,
    sort_rank: 1000,
    created_at: "2026-05-01T00:00:00Z",
    updated_at: "2026-05-01T00:00:00Z",
    ...overrides,
  };
}

function makeSimilarTasks(): SimilarTaskSummary[] {
  return [
    {
      id: "task-1",
      reference_number: 1116,
      title: "Finalise maid",
      status: "scheduled",
      scheduled_date: "2026-05-12",
      completed_at: null,
    },
  ];
}

/** The 409 axios rejects with when the create route finds similar tasks. */
function similarConflict(tasks: SimilarTaskSummary[]) {
  return Object.assign(new Error("Conflict"), {
    isAxiosError: true,
    response: {
      status: 409,
      data: { detail: { code: "similar_tasks", tasks } },
    },
  });
}

describe("QuickAddModal goal-link pill", () => {
  beforeEach(() => {
    vi.mocked(parseTask).mockReset();
    vi.mocked(createTask)
      .mockReset()
      .mockResolvedValue({} as TaskResponse);
    vi.mocked(useGoals)
      .mockReset()
      .mockReturnValue({
        data: [
          makeGoal({ id: "g1", name: "Marathon" }),
          makeGoal({ id: "g2", name: "Read 24 books" }),
        ],
        isLoading: false,
      } as unknown as ReturnType<typeof useGoals>);
  });

  it("renders the goal pill with placeholder 'goal' before parsing", async () => {
    vi.mocked(parseTask).mockResolvedValue(makeParsed());
    renderModal();
    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Call amma" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() =>
      expect(screen.getByText("Call amma")).toBeInTheDocument(),
    );
    const goalTrigger = screen.getByLabelText(/select goal/i);
    expect(goalTrigger.textContent).toBe("goal");
  });

  it("opens dropdown listing only active goals (excludes completed)", async () => {
    vi.mocked(useGoals).mockReturnValue({
      data: [
        makeGoal({ id: "g1", name: "Active goal", status: "active" }),
        makeGoal({ id: "g2", name: "Done goal", status: "completed" }),
      ],
      isLoading: false,
    } as unknown as ReturnType<typeof useGoals>);
    vi.mocked(parseTask).mockResolvedValue(makeParsed());
    renderModal();
    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Call amma" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() =>
      expect(screen.getByText("Call amma")).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByLabelText(/select goal/i));
    expect(screen.getByText("Active goal")).toBeInTheDocument();
    expect(screen.queryByText("Done goal")).not.toBeInTheDocument();
  });

  it("selecting a goal then submitting passes goal_id to createTask", async () => {
    vi.mocked(parseTask).mockResolvedValue(makeParsed({ title: "Run" }));
    renderModal();
    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Run" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() => expect(screen.getByText("Run")).toBeInTheDocument());
    fireEvent.click(screen.getByLabelText(/select goal/i));
    fireEvent.click(screen.getByText("Marathon"));
    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    await waitFor(() => expect(createTask).toHaveBeenCalled());
    expect(vi.mocked(createTask).mock.calls[0][0]).toMatchObject({
      goal_id: "g1",
      life_area: "personal",
    });
  });

  it("preview goal_id seeds the local goalId state", async () => {
    vi.mocked(parseTask).mockResolvedValue(makeParsed({ goal_id: "g2" }));
    renderModal();
    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Read tonight" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() => {
      const trigger = screen.getByLabelText(/select goal/i);
      expect(trigger.textContent).toBe("Read 24 books");
    });
  });

  it("defaults life area from the selected goal before any override", async () => {
    vi.mocked(useGoals).mockReturnValue({
      data: [makeGoal({ id: "g1", name: "Work goal", life_area: "work" })],
      isLoading: false,
    } as unknown as ReturnType<typeof useGoals>);
    vi.mocked(parseTask).mockResolvedValue(
      makeParsed({ goal_id: "g1", title: "Write report" }),
    );
    renderModal();
    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Write report" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() =>
      expect(screen.getByText("Write report")).toBeInTheDocument(),
    );
    expect(screen.getByRole("button", { name: "Work" })).toBeInTheDocument();
  });

  it("keeps a manual life area override even after the goal changes", async () => {
    vi.mocked(useGoals).mockReturnValue({
      data: [
        makeGoal({ id: "g1", name: "Work goal", life_area: "work" }),
        makeGoal({ id: "g2", name: "Personal goal", life_area: "personal" }),
      ],
      isLoading: false,
    } as unknown as ReturnType<typeof useGoals>);
    vi.mocked(parseTask).mockResolvedValue(
      makeParsed({ goal_id: "g1", title: "Write report" }),
    );
    renderModal();
    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Write report" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() =>
      expect(screen.getByText("Write report")).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Work" }));
    fireEvent.click(screen.getByText("Personal"));
    fireEvent.click(screen.getByLabelText(/select goal/i));
    fireEvent.click(screen.getByText("Personal goal"));
    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    await waitFor(() => expect(createTask).toHaveBeenCalled());
    expect(vi.mocked(createTask).mock.calls[0][0]).toMatchObject({
      goal_id: "g2",
      life_area: "personal",
    });
  });
});

describe("QuickAddModal repeat create", () => {
  beforeEach(() => {
    vi.mocked(parseTask).mockReset();
    vi.mocked(createTask).mockReset().mockResolvedValue(makeTask());
    vi.mocked(useGoals)
      .mockReset()
      .mockReturnValue({
        data: [],
        isLoading: false,
      } as unknown as ReturnType<typeof useGoals>);
  });

  async function openPreview() {
    vi.mocked(parseTask).mockResolvedValue(makeParsed({ title: "Workout" }));
    const rendered = renderModal();
    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Workout" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() =>
      expect(screen.getByText("Workout")).toBeInTheDocument(),
    );
    return rendered;
  }

  it("offers a repeat row and sends the rule from the shipped editor", async () => {
    const { onCreated } = await openPreview();

    fireEvent.click(screen.getByRole("button", { name: "Repeat" }));
    fireEvent.click(screen.getByRole("button", { name: "Daily" }));
    fireEvent.click(screen.getByRole("button", { name: "Save repeat" }));
    expect(screen.getByRole("button", { name: "Repeat" })).toHaveTextContent(
      "↻ Every day",
    );

    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    await waitFor(() => expect(createTask).toHaveBeenCalled());
    const payload = vi.mocked(createTask).mock.calls[0][0];
    expect(payload.repeat).toEqual({ freq: "daily", interval: 1 });
    expect(payload.repeat).not.toHaveProperty("weekdays");
    expect(payload.repeat).not.toHaveProperty("month_day");
    expect(onCreated).toHaveBeenCalled();
  });

  it("reports a future-start series' first occurrence instead of a task creation", async () => {
    vi.mocked(createTask).mockResolvedValue({
      series_id: "series-1",
      repeat: {
        freq: "monthly",
        interval: 1,
        weekdays: [],
        month_day: 1,
        until: null,
        count: null,
        start_date: "2026-11-01",
      },
      repeat_label: "Monthly on the 1st",
      first_occurrence_date: "2026-11-01",
    });
    const { onCreated } = await openPreview();

    fireEvent.click(screen.getByRole("button", { name: "Repeat" }));
    fireEvent.click(screen.getByRole("button", { name: "Monthly" }));
    fireEvent.click(screen.getByRole("button", { name: "Save repeat" }));
    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));

    await waitFor(() =>
      expect(screen.getByTestId("series-created")).toBeInTheDocument(),
    );
    expect(screen.getByTestId("series-first-date")).toHaveTextContent(
      "Nov 1, 2026",
    );
    expect(screen.getByText(/Monthly on the 1st/)).toBeInTheDocument();
    expect(onCreated).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(onCreated).toHaveBeenCalled();
  });
});

// --- T3 (#275): the quota cadence create lands on the period, not a day ----

describe("QuickAddModal quota create", () => {
  beforeEach(() => {
    vi.mocked(parseTask).mockReset();
    vi.mocked(createTask).mockReset();
    vi.mocked(useGoals)
      .mockReset()
      .mockReturnValue({
        data: [],
        isLoading: false,
      } as unknown as ReturnType<typeof useGoals>);
  });

  async function openPreview() {
    vi.mocked(parseTask).mockResolvedValue(makeParsed({ title: "Workout" }));
    const rendered = renderModal();
    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Workout" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() =>
      expect(screen.getByText("Workout")).toBeInTheDocument(),
    );
    return rendered;
  }

  it("sends the quota repeat and lands on Any N days this week", async () => {
    vi.mocked(createTask).mockResolvedValue({
      series_id: "series-quota",
      repeat: {
        cadence: "quota",
        period: "week",
        target_count: 4,
        freq: "weekly",
        interval: 1,
        weekdays: [],
        month_day: null,
        until: null,
        count: null,
        start_date: "2026-10-26",
      },
      repeat_label: "4 times a week",
      period_start: "2026-10-26",
      period_end: "2026-11-02",
      target_count: 4,
    });
    const { onCreated } = await openPreview();

    fireEvent.click(screen.getByRole("button", { name: "Repeat" }));
    fireEvent.click(
      screen.getByRole("button", { name: "N times a week/month" }),
    );
    expect(
      screen.getByText(
        "any day counts — nothing is planned for a specific day",
      ),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Increase target" }));
    fireEvent.click(screen.getByRole("button", { name: "Save repeat" }));
    expect(screen.getByRole("button", { name: "Repeat" })).toHaveTextContent(
      "↻ 4 times a week",
    );

    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    await waitFor(() =>
      expect(screen.getByTestId("quota-created")).toBeInTheDocument(),
    );

    expect(vi.mocked(createTask).mock.calls[0][0].repeat).toEqual({
      cadence: "quota",
      period: "week",
      target_count: 4,
    });
    expect(screen.getByTestId("quota-landing")).toHaveTextContent(
      "Any 4 days this week · 4 left",
    );
    // No invented first day: a quota names no day at all.
    expect(
      screen.queryByText(/The first task appears on/i),
    ).not.toBeInTheDocument();
    expect(screen.queryByTestId("series-created")).not.toBeInTheDocument();
    expect(screen.getByText(/4 times a week/)).toBeInTheDocument();
    expect(onCreated).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(onCreated).toHaveBeenCalled();
  });

  it("defaults a fresh quota to 3 times a week", async () => {
    vi.mocked(createTask).mockResolvedValue({
      series_id: "series-quota",
      repeat: {
        cadence: "quota",
        period: "week",
        target_count: 3,
        freq: "weekly",
        interval: 1,
        weekdays: [],
        month_day: null,
        until: null,
        count: null,
        start_date: "2026-10-26",
      },
      repeat_label: "3 times a week",
      period_start: "2026-10-26",
      period_end: "2026-11-02",
      target_count: 3,
    });
    await openPreview();

    fireEvent.click(screen.getByRole("button", { name: "Repeat" }));
    fireEvent.click(
      screen.getByRole("button", { name: "N times a week/month" }),
    );
    expect(screen.getByLabelText("Quota target")).toHaveTextContent(
      "3 times a week",
    );
    fireEvent.click(screen.getByRole("button", { name: "Save repeat" }));
    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));

    await waitFor(() =>
      expect(screen.getByTestId("quota-landing")).toHaveTextContent(
        "Any 3 days this week · 3 left",
      ),
    );
    expect(vi.mocked(createTask).mock.calls[0][0].repeat).toEqual({
      cadence: "quota",
      period: "week",
      target_count: 3,
    });
  });

  it("creates a monthly quota from the same repeat control", async () => {
    vi.mocked(createTask).mockResolvedValue({
      series_id: "series-month",
      repeat: {
        cadence: "quota",
        period: "month",
        target_count: 4,
        freq: "monthly",
        interval: 1,
        weekdays: [],
        month_day: null,
        until: null,
        count: null,
        start_date: "2026-10-01",
      },
      repeat_label: "4 times a month",
      period_start: "2026-10-01",
      period_end: "2026-11-01",
      target_count: 4,
    });
    await openPreview();

    fireEvent.click(screen.getByRole("button", { name: "Repeat" }));
    fireEvent.click(
      screen.getByRole("button", { name: "N times a week/month" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Month" }));
    expect(screen.getByLabelText("Quota target")).toHaveTextContent(
      "3 times a month",
    );
    fireEvent.click(screen.getByRole("button", { name: "Increase target" }));
    expect(screen.getByLabelText("Quota target")).toHaveTextContent(
      "4 times a month",
    );
    fireEvent.click(screen.getByRole("button", { name: "Save repeat" }));
    expect(screen.getByRole("button", { name: "Repeat" })).toHaveTextContent(
      "↻ 4 times a month",
    );

    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    await waitFor(() =>
      expect(screen.getByTestId("quota-landing")).toHaveTextContent(
        "Any 4 days this month · 4 left",
      ),
    );
    expect(vi.mocked(createTask).mock.calls[0][0].repeat).toEqual({
      cadence: "quota",
      period: "month",
      target_count: 4,
    });
  });
});

// --- T9 (#245): a parsed schedule lands in the shipped repeat control --------

describe("QuickAddModal parsed repeat", () => {
  beforeEach(() => {
    vi.mocked(parseTask).mockReset();
    vi.mocked(createTask).mockReset().mockResolvedValue(makeTask());
    vi.mocked(useGoals)
      .mockReset()
      .mockReturnValue({
        data: [],
        isLoading: false,
      } as unknown as ReturnType<typeof useGoals>);
  });

  async function openPreviewWith(overrides: Partial<ParsedTaskResponse>) {
    const title = overrides.title ?? "Work out";
    vi.mocked(parseTask).mockResolvedValue(makeParsed({ title, ...overrides }));
    const rendered = renderModal();
    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "work out every day" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() => expect(screen.getByText(title)).toBeInTheDocument());
    return rendered;
  }

  it("shows a parsed daily rule as an editable draft and creates with it", async () => {
    const { onCreated } = await openPreviewWith({
      repeat: { freq: "daily", interval: 1 },
    });

    expect(screen.getByRole("button", { name: "Repeat" })).toHaveTextContent(
      "↻ Every day",
    );
    // The shipped editor opens on the parsed rule (an editable draft).
    fireEvent.click(screen.getByRole("button", { name: "Repeat" }));
    expect(screen.getByRole("button", { name: "Daily" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    fireEvent.click(screen.getByRole("button", { name: "Save repeat" }));

    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    await waitFor(() => expect(createTask).toHaveBeenCalled());
    const payload = vi.mocked(createTask).mock.calls[0][0];
    expect(payload.repeat).toEqual({ freq: "daily", interval: 1 });
    expect(onCreated).toHaveBeenCalled();
  });

  it("shows the monthly anchor phrase as monthly on the 1st", async () => {
    await openPreviewWith({
      title: "Pay rent",
      repeat: { freq: "monthly", interval: 1, month_day: 1 },
    });

    expect(screen.getByRole("button", { name: "Repeat" })).toHaveTextContent(
      "↻ Monthly on the 1st",
    );
    fireEvent.click(screen.getByRole("button", { name: "Repeat" }));
    expect(screen.getByRole("button", { name: "Monthly" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByLabelText("Day of month")).toHaveValue(1);

    fireEvent.click(screen.getByRole("button", { name: "Save repeat" }));
    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    await waitFor(() => expect(createTask).toHaveBeenCalled());
    expect(vi.mocked(createTask).mock.calls[0][0].repeat).toEqual({
      freq: "monthly",
      interval: 1,
      month_day: 1,
    });
  });

  it("shows a parsed weekday rule with its days selected", async () => {
    await openPreviewWith({
      title: "Meditate",
      repeat: { freq: "weekly", interval: 1, weekdays: [0, 2, 4] },
    });

    expect(screen.getByRole("button", { name: "Repeat" })).toHaveTextContent(
      "↻ Mon, Wed, Fri",
    );
    fireEvent.click(screen.getByRole("button", { name: "Repeat" }));
    for (const day of [0, 2, 4]) {
      expect(
        screen.getByRole("button", { name: `Day ${day}` }),
      ).toHaveAttribute("aria-pressed", "true");
    }

    fireEvent.click(screen.getByRole("button", { name: "Save repeat" }));
    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    await waitFor(() => expect(createTask).toHaveBeenCalled());
    expect(vi.mocked(createTask).mock.calls[0][0].repeat).toEqual({
      freq: "weekly",
      interval: 1,
      weekdays: [0, 2, 4],
    });
  });

  it("leaves a sentence without schedule language exactly as before", async () => {
    await openPreviewWith({ title: "Call amma", repeat: null });

    expect(screen.getByRole("button", { name: "Repeat" })).toHaveTextContent(
      "Does not repeat",
    );
    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    await waitFor(() => expect(createTask).toHaveBeenCalled());
    expect(vi.mocked(createTask).mock.calls[0][0]).not.toHaveProperty("repeat");
  });
});

// --- duplicate prevention: show similar tasks before creating ---------------

describe("QuickAddModal similar tasks", () => {
  beforeEach(() => {
    vi.mocked(parseTask).mockReset();
    vi.mocked(createTask).mockReset();
    vi.mocked(useGoals)
      .mockReset()
      .mockReturnValue({
        data: [],
        isLoading: false,
      } as unknown as ReturnType<typeof useGoals>);
  });

  async function openPreview(options: RenderModalOptions = {}) {
    vi.mocked(parseTask).mockResolvedValue(makeParsed({ title: "Workout" }));
    const rendered = renderModal(options);
    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Workout" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() =>
      expect(screen.getByText("Workout")).toBeInTheDocument(),
    );
    return rendered;
  }

  it("shows the similar tasks and keeps the preview open on a 409", async () => {
    vi.mocked(createTask).mockRejectedValueOnce(
      similarConflict(makeSimilarTasks()),
    );
    const { onClose, onCreated } = await openPreview();

    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));

    await waitFor(() =>
      expect(screen.getByTestId("similar-tasks")).toBeInTheDocument(),
    );
    expect(
      screen.getByText(/Looks like you already have this/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText("#1116 · Finalise maid · scheduled"),
    ).toBeInTheDocument();
    // The draft is still on screen, so "Create anyway" can retry it.
    expect(screen.getByText("Workout")).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
    expect(onCreated).not.toHaveBeenCalled();
  });

  it("names a repeating match by its next day, with no number or Open task", async () => {
    // A repeat whose first day is still ahead has no row: it is matched by its
    // series, so there is no reference number and no task to open.
    vi.mocked(createTask).mockRejectedValueOnce(
      similarConflict([
        {
          id: "series-1",
          series_id: "series-1",
          reference_number: null,
          title: "Pay for car cleaning",
          status: "scheduled",
          scheduled_date: "2026-12-01",
          completed_at: null,
        },
      ]),
    );
    await openPreview({ onOpenTask: vi.fn() });

    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));

    expect(
      await screen.findByText(
        "Pay for car cleaning · repeating, next Dec 1, 2026",
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Open task" }),
    ).not.toBeInTheDocument();
  });

  it("retries the create with confirm_similar from 'Create anyway'", async () => {
    vi.mocked(createTask)
      .mockRejectedValueOnce(similarConflict(makeSimilarTasks()))
      .mockResolvedValueOnce(makeTask());
    const { onCreated } = await openPreview();

    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Create anyway" }),
    );

    await waitFor(() => expect(onCreated).toHaveBeenCalled());
    expect(vi.mocked(createTask).mock.calls).toHaveLength(2);
    expect(vi.mocked(createTask).mock.calls[1][0]).toMatchObject({
      title: "Workout",
      confirm_similar: true,
    });
  });

  it("creates without a blocker when the match was completed, as context", async () => {
    // ADR-0039 amendment: a completed same-intent task informs, it does not gate.
    vi.mocked(createTask).mockResolvedValueOnce(
      makeTask({
        completed_match: {
          id: "task-0",
          reference_number: 1116,
          title: "Finalise maid",
          status: "done",
          scheduled_date: null,
          completed_at: "2026-10-25T06:30:00",
        },
        completed_match_note:
          "Completed 3 days ago — repeat it or create a new task?",
      }),
    );
    const { onCreated, onClose } = await openPreview();

    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));

    expect(
      await screen.findByTestId("completed-match-context"),
    ).toBeInTheDocument();
    expect(screen.getByTestId("completed-match-task")).toHaveTextContent(
      "#1116 · Finalise maid",
    );
    expect(screen.getByTestId("completed-match-note")).toHaveTextContent(
      "Completed 3 days ago — repeat it or create a new task?",
    );

    // Not a blocker: no similar-tasks panel and no "Create anyway" retry.
    expect(screen.queryByTestId("similar-tasks")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Create anyway" }),
    ).not.toBeInTheDocument();
    expect(vi.mocked(createTask).mock.calls).toHaveLength(1);
    expect(vi.mocked(createTask).mock.calls[0][0]).not.toHaveProperty(
      "confirm_similar",
    );
    // The modal stays open for the context line until the user is done.
    expect(onCreated).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(onCreated).toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("does not show completed-match context when the response has none", async () => {
    vi.mocked(createTask).mockResolvedValueOnce(makeTask());
    const { onCreated } = await openPreview();

    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));

    await waitFor(() => expect(onCreated).toHaveBeenCalled());
    expect(
      screen.queryByTestId("completed-match-context"),
    ).not.toBeInTheDocument();
  });

  it("opens a similar task through onOpenTask", async () => {
    const onOpenTask = vi.fn();
    vi.mocked(createTask).mockRejectedValueOnce(
      similarConflict(makeSimilarTasks()),
    );
    await openPreview({ onOpenTask });

    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    fireEvent.click(await screen.findByRole("button", { name: "Open task" }));

    expect(onOpenTask).toHaveBeenCalledWith("task-1");
  });

  it("shows an inline error and keeps the draft open when opening a task fails", async () => {
    const onOpenTask = vi.fn().mockRejectedValue(new Error("not found"));
    vi.mocked(createTask).mockRejectedValueOnce(
      similarConflict(makeSimilarTasks()),
    );
    const { onClose } = await openPreview({ onOpenTask });

    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    fireEvent.click(await screen.findByRole("button", { name: "Open task" }));

    expect(
      await screen.findByText("Couldn't open that task. Try again."),
    ).toBeInTheDocument();
    expect(screen.getByTestId("similar-tasks")).toBeInTheDocument();
    expect(screen.getByText("Workout")).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("dismisses the add dialog when the user keeps the existing task", async () => {
    vi.mocked(createTask).mockRejectedValueOnce(
      similarConflict(makeSimilarTasks()),
    );
    const { onClose, onCreated } = await openPreview();

    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Keep existing" }),
    );

    expect(onClose).toHaveBeenCalledOnce();
    expect(onCreated).not.toHaveBeenCalled();
    expect(screen.queryByTestId("similar-tasks")).not.toBeInTheDocument();
  });
});

describe("QuickAddModal parsed quota", () => {
  beforeEach(() => {
    vi.mocked(parseTask).mockReset();
    vi.mocked(createTask)
      .mockReset()
      .mockResolvedValue({} as TaskResponse);
    vi.mocked(useGoals)
      .mockReset()
      .mockReturnValue({
        data: [makeGoal({ id: "g1", name: "Marathon" })],
        isLoading: false,
      } as unknown as ReturnType<typeof useGoals>);
  });

  it("arms a parsed quota in the task path instead of dropping it", async () => {
    vi.mocked(parseTask).mockResolvedValue(
      makeParsed({
        title: "Work out",
        repeat: {
          cadence: "quota",
          period: "week",
          target_count: 3,
          freq: "weekly",
        },
      }),
    );
    const { onCreated } = renderModal();

    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "work out 3 times a week" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() =>
      expect(screen.getByText("Work out")).toBeInTheDocument(),
    );

    // The quota shape reaches the repeat control (it used to fall back to
    // "Does not repeat" because the adapter only understood weekday rules).
    expect(screen.getByRole("button", { name: "Repeat" })).toHaveTextContent(
      "3 times a week",
    );

    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    await waitFor(() => expect(createTask).toHaveBeenCalled());
    expect(vi.mocked(createTask).mock.calls[0][0]).toMatchObject({
      title: "Work out",
      repeat: { cadence: "quota", period: "week", target_count: 3 },
    });
    expect(onCreated).toHaveBeenCalled();
  });
});

describe("QuickAddModal habit mode", () => {
  beforeEach(() => {
    vi.mocked(parseTask).mockReset();
    vi.mocked(createTask)
      .mockReset()
      .mockResolvedValue({} as TaskResponse);
    vi.mocked(useGoals)
      .mockReset()
      .mockReturnValue({
        data: [makeGoal({ id: "g1", name: "Marathon" })],
        isLoading: false,
      } as unknown as ReturnType<typeof useGoals>);
  });

  it("opens as a habit: repeat armed, goal fixed, task fields and CTAs gone", () => {
    renderModal({ mode: "habit", initialGoalId: "g1" });

    expect(screen.getByText("New habit")).toBeInTheDocument();
    expect(screen.getByTestId("habit-goal")).toHaveTextContent("Marathon");
    // The repeat is the habit-shaped default, already armed.
    expect(
      screen.getByRole("button", { name: /How often/i }),
    ).toHaveTextContent("3 times a week");
    // No task-only controls on this surface.
    expect(screen.queryByLabelText(/select goal/i)).not.toBeInTheDocument();
    expect(screen.queryByTitle("Due date")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Add to Backlog/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Schedule (optional)")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Create habit/i }),
    ).not.toBeInTheDocument(); // only after the draft preview exists
  });

  it("parses the title and creates a quota habit linked to the fixed goal", async () => {
    vi.mocked(parseTask).mockResolvedValue(makeParsed({ title: "Workout" }));
    const { onCreated } = renderModal({ mode: "habit", initialGoalId: "g1" });

    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "work out 3 times a week" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() =>
      expect(screen.getByText("Workout")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Create habit" }));
    await waitFor(() => expect(createTask).toHaveBeenCalled());
    expect(vi.mocked(createTask).mock.calls[0][0]).toMatchObject({
      title: "Workout",
      goal_id: "g1",
      repeat: { cadence: "quota", period: "week", target_count: 3 },
    });
    expect(onCreated).toHaveBeenCalled();
  });

  it("keeps the parsed quota target over the habit default", async () => {
    vi.mocked(parseTask).mockResolvedValue(
      makeParsed({
        title: "Work out",
        repeat: {
          cadence: "quota",
          period: "week",
          target_count: 2,
          freq: "weekly",
        },
      }),
    );
    renderModal({ mode: "habit", initialGoalId: "g1" });

    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "work out twice a week" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() =>
      expect(screen.getByText("Work out")).toBeInTheDocument(),
    );

    expect(screen.getByRole("button", { name: "How often" })).toHaveTextContent(
      "2 times a week",
    );
  });

  it("warns when the repeat is removed and creates a one-off task", async () => {
    vi.mocked(parseTask).mockResolvedValue(makeParsed({ title: "Workout" }));
    renderModal({ mode: "habit", initialGoalId: "g1" });

    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Workout" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() =>
      expect(screen.getByText("Workout")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: /How often/i }));
    fireEvent.click(screen.getByRole("button", { name: "Remove repeat" }));

    expect(screen.getByTestId("habit-one-off-warning")).toHaveTextContent(
      /one-off task, not a habit/i,
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Create one-off task" }),
    );
    await waitFor(() => expect(createTask).toHaveBeenCalled());
    expect(vi.mocked(createTask).mock.calls[0][0]).not.toHaveProperty("repeat");
  });

  it("reports a created quota habit with the habit landing copy", async () => {
    vi.mocked(parseTask).mockResolvedValue(makeParsed({ title: "Workout" }));
    vi.mocked(createTask).mockResolvedValue({
      series_id: "s1",
      repeat: {
        cadence: "quota",
        period: "week",
        target_count: 3,
        freq: "weekly",
        interval: 1,
        weekdays: [],
        month_day: null,
        until: null,
        count: null,
        start_date: "2026-10-27",
      },
      repeat_label: "3 times a week",
      period_start: "2026-10-26",
      period_end: "2026-11-02",
      target_count: 3,
    });
    renderModal({ mode: "habit", initialGoalId: "g1" });

    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Workout" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await waitFor(() =>
      expect(screen.getByText("Workout")).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Create habit" }));

    expect(await screen.findByText("Habit created")).toBeInTheDocument();
    expect(screen.getByTestId("quota-landing")).toHaveTextContent(
      /Any 3 days this week/i,
    );
  });
});

// --- #286: a failed parse never strands quick-add --------------------------

describe("QuickAddModal parse failure", () => {
  beforeEach(() => {
    vi.mocked(parseTask).mockReset();
    vi.mocked(createTask).mockReset().mockResolvedValue({
      id: "task-1",
      user_id: "u1",
      reference_number: 1000,
      title: "Call amma",
      description: null,
      priority: 3,
      status: "confirmed",
      due_date: null,
      goal_id: null,
      life_area: "personal",
      source_id: null,
      ai_reasoning: null,
      estimated_minutes: null,
      effort_level: null,
      effort_category: null,
      scheduled_date: null,
      scheduled_time: null,
      completed_at: null,
      deferred_count: 0,
      comment_count: 0,
      sort_rank: 1000,
      created_at: "2026-05-01T00:00:00Z",
      updated_at: "2026-05-01T00:00:00Z",
    });
    vi.mocked(useGoals)
      .mockReset()
      .mockReturnValue({
        data: [],
        isLoading: false,
      } as unknown as ReturnType<typeof useGoals>);
  });

  it("keeps the typed sentence as an editable draft when the parse rejects", async () => {
    vi.mocked(parseTask).mockRejectedValue(new Error("parse route is down"));
    renderModal();

    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "call amma" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));

    // The rejection is caught: a quiet line appears and the spinner stops.
    const line = await screen.findByTestId("parse-error");
    expect(line).toHaveTextContent(
      "Couldn't parse that — you can still fill it in below.",
    );
    // The spinner stopped and the form below is usable; the Parse button is
    // replaced by the editable draft rather than stuck loading.
    expect(
      screen.getByRole("button", { name: /Add to Backlog/i }),
    ).not.toBeDisabled();
    expect(screen.getByPlaceholderText(/Type naturally/i)).toBeInTheDocument();

    // The sentence becomes an ordinary editable draft, so create still works.
    await waitFor(() =>
      expect(screen.getByText("call amma")).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    await waitFor(() => expect(createTask).toHaveBeenCalled());
    expect(vi.mocked(createTask).mock.calls[0][0].title).toBe("call amma");
    expect(vi.mocked(createTask).mock.calls[0][0]).not.toHaveProperty("repeat");
  });

  it("resets fields inferred by an earlier parse when a reparse fails", async () => {
    vi.mocked(parseTask)
      .mockResolvedValueOnce(
        makeParsed({
          title: "Work out",
          priority: 1,
          estimated_minutes: 60,
          due_date: "2026-05-08",
        }),
      )
      .mockRejectedValueOnce(new Error("parse route is down"));
    renderModal();

    const input = screen.getByPlaceholderText(/Type naturally/i);
    fireEvent.change(input, { target: { value: "work out" } });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await screen.findByText("Work out");

    // Reparse a different sentence; the failure must not keep the first parse's
    // priority/estimate/due behind the new title.
    fireEvent.change(input, { target: { value: "call amma" } });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await screen.findByTestId("parse-error");
    expect(screen.getByText("call amma")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));
    await waitFor(() => expect(createTask).toHaveBeenCalled());
    const payload = vi.mocked(createTask).mock.calls[0][0];
    expect(payload.title).toBe("call amma");
    expect(payload.priority).toBe(3);
    // The create payload omits unset fields rather than sending null.
    expect(payload.estimated_minutes ?? null).toBeNull();
    expect(payload.due_date ?? null).toBeNull();
  });

  it("clears the parse-failure line when the sentence is edited", async () => {
    vi.mocked(parseTask).mockRejectedValue(new Error("nope"));
    renderModal();

    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "call amma" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await screen.findByTestId("parse-error");

    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "call appa" },
    });

    expect(screen.queryByTestId("parse-error")).not.toBeInTheDocument();
  });
});

describe("QuickAddModal planned cost", () => {
  const emptyBudget: FinanceTaskBudget = {
    task_id: "task-42",
    planned_minor: null,
    actual_minor: 0,
    variance_minor: null,
    planned_head_id: null,
    linked_expenses: [],
  };

  beforeEach(() => {
    vi.mocked(parseTask)
      .mockReset()
      .mockResolvedValue(makeParsed({ title: "Electrician" }));
    vi.mocked(createTask)
      .mockReset()
      .mockResolvedValue(makeTask({ id: "task-42", title: "Electrician" }));
    vi.mocked(putTaskBudget)
      .mockReset()
      .mockResolvedValue({
        ...emptyBudget,
        planned_minor: 50000,
        variance_minor: -50000,
      });
    vi.mocked(useGoals)
      .mockReset()
      .mockReturnValue({
        data: [],
        isLoading: false,
      } as unknown as ReturnType<typeof useGoals>);
  });

  async function parseDraft() {
    renderModal();
    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Electrician" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await screen.findByText("Electrician");
  }

  it("offers an optional planned-cost field on the draft", async () => {
    await parseDraft();

    expect(
      screen.getByLabelText(/planned cost in rupees/i),
    ).toBeInTheDocument();
  });

  it("sets the created task's planned cost in minor units", async () => {
    const { onCreated } = renderModal();
    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Electrician" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await screen.findByText("Electrician");

    fireEvent.change(screen.getByLabelText(/planned cost in rupees/i), {
      target: { value: "500" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));

    await waitFor(() =>
      expect(putTaskBudget).toHaveBeenCalledWith("task-42", {
        planned_minor: 50000,
      }),
    );
    expect(onCreated).toHaveBeenCalled();
  });

  it("does not call the budget endpoint when no planned cost is entered", async () => {
    const { onCreated } = renderModal();
    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Electrician" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await screen.findByText("Electrician");
    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));

    await waitFor(() => expect(createTask).toHaveBeenCalled());
    expect(putTaskBudget).not.toHaveBeenCalled();
    expect(onCreated).toHaveBeenCalled();
  });

  it("refuses a malformed planned cost before creating the task", async () => {
    await parseDraft();

    fireEvent.change(screen.getByLabelText(/planned cost in rupees/i), {
      target: { value: "abc" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));

    expect(
      screen.getByText("Planned cost should be an amount like 2,400."),
    ).toBeInTheDocument();
    expect(createTask).not.toHaveBeenCalled();
  });

  it("keeps the create and points at the task when the planned cost write fails", async () => {
    vi.mocked(putTaskBudget).mockRejectedValue(new Error("offline"));
    const { onCreated } = renderModal();
    fireEvent.change(screen.getByPlaceholderText(/Type naturally/i), {
      target: { value: "Electrician" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Parse" }));
    await screen.findByText("Electrician");
    fireEvent.change(screen.getByLabelText(/planned cost in rupees/i), {
      target: { value: "500" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add to Backlog/i }));

    expect(
      await screen.findByTestId("planned-cost-save-failed"),
    ).toHaveTextContent("The planned cost didn't save");
    expect(createTask).toHaveBeenCalled();
    expect(onCreated).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(onCreated).toHaveBeenCalled();
  });
});
