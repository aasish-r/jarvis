import { DndContext } from "@dnd-kit/core";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TaskCard } from "../components/TaskCard";
import type { TaskResponse } from "../types/tasks";

vi.mock("../api/tasks", () => ({
  completeTask: vi.fn(),
}));

function makeTask(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return {
    id: "t-1",
    user_id: "u1",
    reference_number: 1000,
    title: "Test task",
    description: null,
    priority: 3,
    status: "scheduled",
    due_date: null,
    goal_id: null,
    source_id: null,
    ai_reasoning: null,
    estimated_minutes: null,
    effort_level: null,
    effort_category: null,
    scheduled_date: "2026-05-23",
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

function renderCard(task: TaskResponse) {
  return render(
    <DndContext>
      <TaskCard task={task} onUpdate={vi.fn()} onOpenDetail={vi.fn()} />
    </DndContext>,
  );
}

function findCardWrapper(container: HTMLElement, title: string): HTMLElement {
  const titleEl = screen.getByText(title);
  let node: HTMLElement | null = titleEl;
  while (node && node !== container) {
    if (node.getAttribute("role") === "button" && node.tabIndex === 0) {
      return node;
    }
    node = node.parentElement;
  }
  throw new Error("could not find TaskCard wrapper");
}

describe("TaskCard recurring surfaces", () => {
  it("shows the quiet repeat badge on an occurrence", () => {
    renderCard(makeTask({ title: "Work out", repeat_label: "Daily" }));

    expect(screen.getByText("↻ Daily")).toBeInTheDocument();
  });

  it("shows no repeat badge on a one-off task", () => {
    renderCard(makeTask({ title: "Buy milk" }));

    expect(screen.queryByText(/↻/)).not.toBeInTheDocument();
  });

  it("names the occurrence's own day beside the cadence", () => {
    renderCard(
      makeTask({
        title: "Work out",
        repeat_label: "Daily",
        series_id: "series-1",
        scheduled_date: "2026-10-27",
      }),
    );

    expect(screen.getByText("↻ Daily")).toBeInTheDocument();
    expect(screen.getByText("Tue, Oct 27")).toBeInTheDocument();
    expect(
      screen.getByLabelText("Occurrence on Tue, Oct 27"),
    ).toBeInTheDocument();
  });

  it("follows the occurrence when its day moves", () => {
    const { rerender } = renderCard(
      makeTask({
        title: "Work out",
        repeat_label: "Daily",
        series_id: "series-1",
        scheduled_date: "2026-10-27",
      }),
    );
    expect(screen.getByText("Tue, Oct 27")).toBeInTheDocument();

    rerender(
      <DndContext>
        <TaskCard
          task={makeTask({
            title: "Work out",
            repeat_label: "Daily",
            series_id: "series-1",
            scheduled_date: "2026-10-28",
          })}
          onUpdate={vi.fn()}
          onOpenDetail={vi.fn()}
        />
      </DndContext>,
    );

    expect(screen.getByText("Wed, Oct 28")).toBeInTheDocument();
    expect(screen.queryByText("Tue, Oct 27")).not.toBeInTheDocument();
  });

  it("names no day on a one-off task, even a scheduled one", () => {
    renderCard(makeTask({ title: "Buy milk", scheduled_date: "2026-10-27" }));

    expect(screen.queryByText("Tue, Oct 27")).not.toBeInTheDocument();
  });

  it("still names the day once the repeat is removed", () => {
    renderCard(
      makeTask({
        title: "Old habit",
        repeat_label: null,
        series_id: "series-1",
        scheduled_date: "2026-10-27",
      }),
    );

    expect(screen.getByText("Tue, Oct 27")).toBeInTheDocument();
  });

  it("renders a Missed occurrence muted, labelled, and without a completion checkbox", () => {
    const { container } = renderCard(
      makeTask({
        title: "Monday workout",
        status: "skipped",
        missed: true,
        repeat_label: "Daily",
      }),
    );

    expect(screen.getByText("Missed")).toBeInTheDocument();
    const wrapper = findCardWrapper(container, "Monday workout");
    // Muted, never red or struck through.
    expect(wrapper.className).toContain("opacity-60");
    expect(wrapper.className).not.toContain("line-through");
    // Only the selection control remains: no way to "complete" a closed day.
    expect(wrapper.querySelectorAll("button")).toHaveLength(1);
    expect(
      screen.getByRole("button", { name: "Select Monday workout" }),
    ).toBeInTheDocument();
  });

  it("keeps the completion checkbox for an ordinary open occurrence", () => {
    const { container } = renderCard(
      makeTask({ title: "Today's workout", repeat_label: "Daily" }),
    );

    const wrapper = findCardWrapper(container, "Today's workout");
    expect(wrapper.querySelectorAll("button")).toHaveLength(2);
  });
});
