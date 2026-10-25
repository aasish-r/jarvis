import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { TaskEvent, TaskResponse } from "../types/tasks";

vi.mock("../api/tasks", () => ({
  updateTask: vi.fn(),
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

import { getTaskEvents } from "../api/tasks";
import { useGoals } from "../hooks/useGoals";
import { TaskDetailModal } from "../components/TaskDetailModal";
import { ConfirmProvider } from "../ui";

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

function renderModal(task: TaskResponse) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ConfirmProvider>
        <TaskDetailModal task={task} onClose={vi.fn()} onUpdate={vi.fn()} />
      </ConfirmProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.mocked(getTaskEvents).mockReset().mockResolvedValue([]);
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
