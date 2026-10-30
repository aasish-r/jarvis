import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { TaskEvent, TaskResponse } from "../types/tasks";

vi.mock("../api/tasks", () => ({
  updateTask: vi.fn(),
  updateTaskSeries: vi.fn(),
  getTaskEvents: vi.fn(),
  completeTask: vi.fn(),
  startTask: vi.fn(),
  scheduleTask: vi.fn(),
  deferTask: vi.fn(),
  skipTask: vi.fn(),
  deleteTask: vi.fn(),
}));

vi.mock("../hooks/useGoals", () => ({
  useGoals: vi.fn(),
}));

vi.mock("../api/comments", () => ({
  listComments: vi.fn().mockResolvedValue([]),
}));

vi.mock("../api/finance");

import { getTaskEvents, updateTask, updateTaskSeries } from "../api/tasks";
import { fetchOverview, getTaskBudget } from "../api/finance";
import { useGoals } from "../hooks/useGoals";
import { TaskDetailModal } from "../components/TaskDetailModal";
import { ConfirmProvider, ToastProvider } from "../ui";

function makeTask(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return {
    id: "task-1",
    user_id: "u1",
    reference_number: 1000,
    title: "Sample task",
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

function renderModal(task: TaskResponse, onUpdate = vi.fn()) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <ConfirmProvider>
          <TaskDetailModal task={task} onClose={vi.fn()} onUpdate={onUpdate} />
        </ConfirmProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
  return { onUpdate };
}

const dailyRule = {
  freq: "daily" as const,
  interval: 1,
  weekdays: [],
  month_day: null,
  until: null,
  count: null,
  start_date: "2026-10-26",
};

const weeklyRule = {
  freq: "weekly" as const,
  interval: 1,
  weekdays: [0, 2, 4],
  month_day: null,
  until: null,
  count: null,
  start_date: "2026-10-26",
};

beforeEach(() => {
  vi.mocked(getTaskEvents).mockReset().mockResolvedValue([]);
  vi.mocked(updateTask).mockReset();
  vi.mocked(updateTaskSeries).mockReset();
  vi.mocked(fetchOverview)
    .mockReset()
    .mockResolvedValue({
      available_minor: 0,
      currency: "INR",
      window: { start: "2026-10-30", end: "2026-11-29" },
      components: {
        money_on_hand_minor: 0,
        card_dues_minor: 0,
        bills_due_minor: 0,
        planned_task_costs_minor: 0,
        buffer_minor: 0,
      },
      accounts: [],
      bills: [],
      planned_tasks: [],
      month: { month: "2026-10", total_minor: 0, one_off_minor: 0 },
    });
  vi.mocked(getTaskBudget).mockReset().mockResolvedValue({
    task_id: "task-1",
    planned_minor: null,
    actual_minor: 0,
    variance_minor: null,
    planned_head_id: null,
    linked_expenses: [],
  });
  vi.mocked(useGoals).mockReturnValue({
    data: [],
    isLoading: false,
  } as unknown as ReturnType<typeof useGoals>);
});

describe("TaskDetailModal recurring surfaces", () => {
  it("shows the repeat label and cadence", () => {
    renderModal(makeTask({ repeat_label: "Mon, Wed, Fri" }));

    expect(screen.getByText("Repeat")).toBeInTheDocument();
    expect(screen.getByText("Mon, Wed, Fri")).toBeInTheDocument();
  });

  it("shows the muted Missed line and the auto-skip event for a Missed row", async () => {
    vi.mocked(getTaskEvents).mockResolvedValue([
      {
        id: "e1",
        task_id: "task-1",
        from_status: "scheduled",
        to_status: "skipped",
        reason: "not marked within 2 days",
        metadata: { auto_skipped: true },
        created_at: "2026-10-24T08:00:00Z",
      } satisfies TaskEvent,
    ]);
    renderModal(
      makeTask({
        title: "Monday workout",
        status: "skipped",
        missed: true,
        repeat_label: "Daily",
      }),
    );

    const missedLine = screen.getByText("Missed · no entry within 2 days");
    expect(missedLine).toBeInTheDocument();
    expect(missedLine.className).toContain("text-text-muted");
    expect(missedLine.className).not.toContain("accent-red");

    expect(
      await screen.findByText(/not marked within 2 days/),
    ).toBeInTheDocument();
  });

  it("shows no Missed line on an ordinary occurrence", () => {
    renderModal(makeTask({ repeat_label: "Daily" }));

    expect(
      screen.queryByText("Missed · no entry within 2 days"),
    ).not.toBeInTheDocument();
  });
});

describe("TaskDetailModal repeat editor", () => {
  it("edits the repeat rule from now through the ordinary task update", async () => {
    vi.mocked(updateTask).mockResolvedValue(
      makeTask({ repeat: weeklyRule, repeat_label: "Mon, Wed, Fri" }),
    );
    const { onUpdate } = renderModal(
      makeTask({
        status: "scheduled",
        repeat: dailyRule,
        repeat_label: "Every day",
        scheduled_date: "2026-10-26",
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Edit repeat" }));
    fireEvent.click(screen.getByRole("button", { name: "Weekly" }));
    fireEvent.click(screen.getByRole("button", { name: "Save repeat" }));

    await waitFor(() =>
      expect(updateTask).toHaveBeenCalledWith("task-1", {
        repeat: { freq: "weekly", interval: 1, weekdays: [0] },
      }),
    );
    await waitFor(() => expect(onUpdate).toHaveBeenCalled());
    expect(
      screen.queryByRole("button", { name: "Save repeat" }),
    ).not.toBeInTheDocument();
  });

  it("removes the repeat with quiet copy that future days stop", async () => {
    vi.mocked(updateTask).mockResolvedValue(
      makeTask({ repeat: null, repeat_label: null }),
    );
    const { onUpdate } = renderModal(
      makeTask({
        status: "scheduled",
        repeat: dailyRule,
        repeat_label: "Every day",
        scheduled_date: "2026-10-26",
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Edit repeat" }));
    expect(
      screen.getByText("Future days stop; past days stay."),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove repeat" }));

    await waitFor(() =>
      expect(updateTask).toHaveBeenCalledWith("task-1", { repeat: null }),
    );
    await waitFor(() => expect(onUpdate).toHaveBeenCalled());
  });

  it("blocks saving and shows the shipped validation message on an invalid rule", () => {
    renderModal(
      makeTask({
        status: "scheduled",
        repeat: dailyRule,
        repeat_label: "Every day",
        scheduled_date: "2026-10-26",
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Edit repeat" }));
    fireEvent.click(screen.getByRole("button", { name: "Weekly" }));
    fireEvent.click(screen.getByLabelText("Day 0"));

    expect(screen.getByText("Pick at least one weekday.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save repeat" })).toBeDisabled();
    expect(updateTask).not.toHaveBeenCalled();
  });

  it("does not offer the series write on a resolved occurrence", () => {
    renderModal(
      makeTask({
        status: "done",
        repeat: dailyRule,
        repeat_label: "Every day",
      }),
    );

    expect(screen.getByText("Every day")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Edit repeat" }),
    ).not.toBeInTheDocument();
  });

  it("leaves a one-off task's repeat row read-only", () => {
    renderModal(makeTask());

    expect(
      screen.queryByRole("button", { name: "Edit repeat" }),
    ).not.toBeInTheDocument();
    expect(screen.getByLabelText("Repeat cadence")).toHaveTextContent("—");
  });
});

// --- T3 (#275): a quota series edits and stops through the series route -----

const quotaRule = {
  cadence: "quota" as const,
  period: "week" as const,
  target_count: 3,
  freq: "weekly" as const,
  interval: 1,
  weekdays: [],
  month_day: null,
  until: null,
  count: null,
  start_date: "2026-10-26",
};

function makeQuotaTask(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return makeTask({
    status: "confirmed",
    series_id: "series-quota",
    repeat: quotaRule,
    repeat_label: "3 times a week",
    ...overrides,
  });
}

describe("TaskDetailModal quota series", () => {
  it("edits the target through PATCH /tasks/series/{series_id}", async () => {
    vi.mocked(updateTaskSeries).mockResolvedValue({
      series_id: "series-quota",
      repeat: { ...quotaRule, target_count: 4 },
      repeat_label: "4 times a week",
      period_start: "2026-10-26",
      period_end: "2026-11-02",
      target_count: 4,
    });
    const { onUpdate } = renderModal(makeQuotaTask());

    fireEvent.click(screen.getByRole("button", { name: "Edit repeat" }));
    expect(screen.getByLabelText("Quota target")).toHaveTextContent(
      "3 times a week",
    );
    fireEvent.click(screen.getByRole("button", { name: "Increase target" }));
    fireEvent.click(screen.getByRole("button", { name: "Save repeat" }));

    await waitFor(() =>
      expect(updateTaskSeries).toHaveBeenCalledWith("series-quota", {
        cadence: "quota",
        period: "week",
        target_count: 4,
      }),
    );
    expect(updateTask).not.toHaveBeenCalled();
    await waitFor(() => expect(onUpdate).toHaveBeenCalled());
    expect(screen.getByText("4 times a week")).toBeInTheDocument();
  });

  it("flips a quota to fixed days through the same series route", async () => {
    vi.mocked(updateTaskSeries).mockResolvedValue({
      series_id: "series-quota",
      repeat: {
        cadence: "date_set",
        freq: "weekly",
        interval: 1,
        weekdays: [0],
        month_day: null,
        until: null,
        count: null,
        start_date: "2026-10-26",
      },
      repeat_label: "Mon",
      period_start: null,
      period_end: null,
      target_count: null,
    });
    renderModal(
      makeQuotaTask({
        series_id: "series-quota",
        repeat_label: "3 times a week",
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Edit repeat" }));
    fireEvent.click(screen.getByRole("button", { name: "Weekly" }));
    // The quota's anchor is a Monday, so switching to fixed days seeds Mon.
    expect(screen.getByLabelText("Day 0")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    fireEvent.click(screen.getByRole("button", { name: "Save repeat" }));

    await waitFor(() =>
      expect(updateTaskSeries).toHaveBeenCalledWith("series-quota", {
        freq: "weekly",
        interval: 1,
        weekdays: [0],
      }),
    );
    expect(updateTask).not.toHaveBeenCalled();
  });

  it("stops a quota with repeat: null and the quota stop copy", async () => {
    vi.mocked(updateTaskSeries).mockResolvedValue({
      series_id: "series-quota",
      repeat: null,
      repeat_label: null,
      period_start: null,
      period_end: null,
      target_count: null,
    });
    const { onUpdate } = renderModal(makeQuotaTask());

    fireEvent.click(screen.getByRole("button", { name: "Edit repeat" }));
    expect(
      screen.getByText("Future weeks stop; logged days stay."),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove repeat" }));

    await waitFor(() =>
      expect(updateTaskSeries).toHaveBeenCalledWith("series-quota", null),
    );
    expect(updateTask).not.toHaveBeenCalled();
    await waitFor(() => expect(onUpdate).toHaveBeenCalled());
    expect(screen.getByLabelText("Repeat cadence")).toHaveTextContent("—");
  });
});
