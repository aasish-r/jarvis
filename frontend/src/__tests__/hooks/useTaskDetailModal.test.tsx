import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { TaskResponse } from "../../types/tasks";

vi.mock("../../api/tasks", () => ({
  updateTask: vi.fn(),
  updateTaskSeries: vi.fn(),
  unscheduleTask: vi.fn(),
  getTaskEvents: vi.fn().mockResolvedValue([]),
  completeTask: vi.fn(),
  startTask: vi.fn(),
  scheduleTask: vi.fn(),
  deferTask: vi.fn(),
  skipTask: vi.fn(),
  deleteTask: vi.fn(),
}));

vi.mock("../../hooks/useGoals", () => ({
  useGoals: vi.fn(() => ({ data: [] })),
}));

import { unscheduleTask, updateTask } from "../../api/tasks";
import { useTaskDetailModal } from "../../hooks/useTaskDetailModal";

function makeTask(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return {
    id: "task-1",
    user_id: "u1",
    reference_number: 1000,
    title: "Sample task",
    description: null,
    priority: 3,
    status: "done",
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

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

function renderModal(task: TaskResponse) {
  return renderHook(
    () => useTaskDetailModal({ task, onClose: vi.fn(), onUpdate: vi.fn() }),
    { wrapper },
  );
}

function menuLabels(task: TaskResponse): string[] {
  return renderModal(task)
    .result.current.statusMenuItems()
    .map((i) => i.label);
}

describe("useTaskDetailModal status menu (governed by taskStatus)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("offers done → in progress even without a scheduled date", () => {
    expect(
      menuLabels(makeTask({ status: "done", scheduled_date: null })),
    ).toContain("Move to in progress");
  });

  it("labels the done reopen move by the destination it reaches", () => {
    // No scheduled date: reactivateStatus lands in confirmed, so the move is
    // "Move to backlog", not the old hard-coded "Move to scheduled".
    expect(
      menuLabels(makeTask({ status: "done", scheduled_date: null })),
    ).toEqual(["Move to in progress", "Move to backlog"]);
    expect(
      menuLabels(makeTask({ status: "done", scheduled_date: "2026-09-16" })),
    ).toEqual(["Move to in progress", "Move to scheduled"]);
  });

  it("moves a done task to in progress through the table's edge", async () => {
    const { result } = renderModal(
      makeTask({ status: "done", scheduled_date: null }),
    );
    const item = result.current
      .statusMenuItems()
      .find((i) => i.label === "Move to in progress");
    await act(async () => {
      await item?.onSelect();
    });
    expect(updateTask).toHaveBeenCalledWith("task-1", {
      status: "in_progress",
    });
  });

  it("reopens a done task without a scheduled date into confirmed", async () => {
    const { result } = renderModal(
      makeTask({ status: "done", scheduled_date: null }),
    );
    const item = result.current
      .statusMenuItems()
      .find((i) => i.label === "Move to backlog");
    await act(async () => {
      await item?.onSelect();
    });
    expect(unscheduleTask).toHaveBeenCalledWith("task-1");
    expect(updateTask).not.toHaveBeenCalledWith("task-1", {
      status: "confirmed",
    });
  });

  it("moves a scheduled task to the backlog by clearing its day", async () => {
    // Backlog means unscheduled: TODAY is date-based, so keeping the date would
    // leave the card (and its time) on today's board after the user asked for
    // backlog. This is the same write the Tasks workspace's unschedule uses.
    const { result } = renderModal(
      makeTask({ status: "scheduled", scheduled_date: "2026-09-16" }),
    );
    const item = result.current
      .statusMenuItems()
      .find((i) => i.label === "Move to backlog");
    await act(async () => {
      await item?.onSelect();
    });
    expect(unscheduleTask).toHaveBeenCalledWith("task-1");
  });

  it("reopens a skipped task into the destination its label names", async () => {
    const { result } = renderModal(
      makeTask({ status: "skipped", scheduled_date: "2026-09-16" }),
    );
    const labels = result.current.statusMenuItems().map((i) => i.label);
    expect(labels).toEqual(["Move to scheduled", "Move to backlog"]);
    const item = result.current
      .statusMenuItems()
      .find((i) => i.label === "Move to scheduled");
    await act(async () => {
      await item?.onSelect();
    });
    expect(updateTask).toHaveBeenCalledWith("task-1", { status: "scheduled" });
  });
});
