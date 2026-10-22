import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TaskDetailModal } from "../../components/TaskDetailModal";
import { ConfirmProvider } from "../../ui";
import { todayLocalIso } from "../../lib/dates";
import type { TaskResponse } from "../../types/tasks";

vi.mock("../../api/tasks", () => ({
  getTaskEvents: vi.fn(async () => []),
  updateTask: vi.fn(async () => ({})),
  completeTask: vi.fn(async () => ({})),
  deleteTask: vi.fn(async () => undefined),
  scheduleTask: vi.fn(async () => ({})),
  startTask: vi.fn(async () => ({})),
  skipTask: vi.fn(async () => ({})),
  deferTask: vi.fn(async () => ({})),
}));

vi.mock("../../api/comments", () => ({
  listComments: vi.fn(async () => []),
  createComment: vi.fn(async () => ({})),
  updateComment: vi.fn(async () => ({})),
  deleteComment: vi.fn(async () => undefined),
  signUpload: vi.fn(async () => ({})),
  finalizeAttachment: vi.fn(async () => undefined),
  viewUrl: vi.fn(() => ""),
  uploadFileToGcs: vi.fn(async () => undefined),
}));

vi.mock("../../hooks/useGoals", () => ({
  useGoals: () => ({ data: [] }),
}));

function task(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return {
    id: "task-1",
    user_id: "user-1",
    reference_number: 7,
    title: "Draft the coaching summary",
    description: null,
    priority: 2,
    status: "scheduled",
    due_date: null,
    goal_id: null,
    life_area: "work",
    source_id: null,
    ai_reasoning: null,
    estimated_minutes: 60,
    effort_level: null,
    effort_category: null,
    scheduled_date: todayLocalIso(),
    scheduled_time: "10:00",
    completed_at: null,
    deferred_count: 0,
    sort_rank: 0,
    comment_count: 0,
    created_at: "2026-10-20T09:00:00",
    updated_at: "2026-10-20T09:00:00",
    ...overrides,
  };
}

function renderModal(taskOverrides: Partial<TaskResponse> = {}) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const onResolve = vi.fn();
  render(
    <QueryClientProvider client={queryClient}>
      <ConfirmProvider>
        <TaskDetailModal
          task={task(taskOverrides)}
          onClose={vi.fn()}
          onUpdate={vi.fn()}
          onResolve={onResolve}
        />
      </ConfirmProvider>
    </QueryClientProvider>,
  );
  return { onResolve };
}

describe("TaskDetailModal resolve entry point", () => {
  it("offers Resolve for a scheduled task and hands the whole task over", () => {
    const { onResolve } = renderModal();

    fireEvent.click(screen.getByRole("button", { name: "Resolve task" }));

    expect(onResolve).toHaveBeenCalledTimes(1);
    expect(onResolve.mock.calls[0][0]).toMatchObject({
      id: "task-1",
      scheduled_date: todayLocalIso(),
      scheduled_time: "10:00",
    });
  });

  it("hides Resolve for a task with no scheduled day", () => {
    renderModal({ scheduled_date: null, scheduled_time: null });

    expect(screen.queryByRole("button", { name: "Resolve task" })).toBeNull();
  });

  it("hides Resolve for a task already done", () => {
    renderModal({ status: "done" });

    expect(screen.queryByRole("button", { name: "Resolve task" })).toBeNull();
  });
});
