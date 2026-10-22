import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { TaskCard } from "../../components/TaskCard";
import type { TaskResponse } from "../../types/tasks";

function makeTask(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return {
    id: "t1",
    user_id: "u1",
    reference_number: 1000,
    title: "x",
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
    ...overrides,
  };
}

describe("TaskCard comment count chip", () => {
  it("shows its task reference", () => {
    render(
      <TaskCard task={makeTask()} onUpdate={vi.fn()} onOpenDetail={vi.fn()} />,
    );
    expect(screen.getByText("#1000")).toBeInTheDocument();
  });

  it("shows chip when comment_count > 0", () => {
    const task = makeTask({ comment_count: 3 });
    render(<TaskCard task={task} onUpdate={vi.fn()} onOpenDetail={vi.fn()} />);
    expect(screen.getByText(/💬 3/)).toBeInTheDocument();
  });

  it("hides chip when comment_count is 0", () => {
    const task = makeTask({ comment_count: 0 });
    render(<TaskCard task={task} onUpdate={vi.fn()} onOpenDetail={vi.fn()} />);
    expect(screen.queryByText(/💬/)).not.toBeInTheDocument();
  });

  it("shows the life area chip", () => {
    const task = makeTask({ life_area: "work" });
    render(<TaskCard task={task} onUpdate={vi.fn()} onOpenDetail={vi.fn()} />);
    expect(screen.getByText("Work")).toBeInTheDocument();
  });
});
