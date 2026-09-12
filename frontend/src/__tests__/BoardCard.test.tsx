import { DndContext } from "@dnd-kit/core";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BoardCard } from "../components/BoardCard";
import type { TaskResponse } from "../types/tasks";

function makeTask(overrides: Partial<TaskResponse>): TaskResponse {
  return {
    id: "t-1",
    user_id: "u1",
    reference_number: 1000,
    title: "Test task",
    description: null,
    priority: 3,
    status: "in_progress",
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

function renderCard(props: {
  task: TaskResponse;
  completing?: boolean;
  column?: "in_progress" | "scheduled" | "confirmed";
}) {
  return render(
    <DndContext>
      <BoardCard
        task={props.task}
        column={props.column ?? "in_progress"}
        completing={props.completing}
        onOpen={vi.fn()}
      />
    </DndContext>,
  );
}

describe("BoardCard task references", () => {
  it("shows its task reference", () => {
    renderCard({ task: makeTask({ reference_number: 4827 }) });
    expect(screen.getByText("#4827")).toBeInTheDocument();
  });
});

function findCardWrapper(container: HTMLElement): HTMLElement {
  const node = container.querySelector("[data-task-id]");
  if (!node) throw new Error("could not find BoardCard wrapper");
  return node as HTMLElement;
}

describe("BoardCard completion fade animation (Phase 6 Plan 03)", () => {
  it("renders completing classes when completing=true", () => {
    const task = makeTask({ title: "Fading task" });
    const { container } = renderCard({ task, completing: true });

    const card = findCardWrapper(container);
    expect(card.className).toContain("motion-safe:opacity-0");
    expect(card.className).toContain("motion-safe:transition-opacity");
    expect(card.className).toContain("motion-safe:duration-200");
  });

  it("omits fade classes when completing is false (default)", () => {
    const task = makeTask({ title: "Stable task" });
    const { container } = renderCard({ task });

    const card = findCardWrapper(container);
    expect(card.className).not.toContain("motion-safe:opacity-0");
    expect(card.className).not.toContain("motion-safe:transition-opacity");
  });

  it("preserves the high-priority red border-l when completing=true", () => {
    const task = makeTask({ priority: 1, title: "P1 task" });
    const { container } = renderCard({ task, completing: true });

    const card = findCardWrapper(container);
    expect(card.className).toContain("border-l-accent-red");
    expect(card.className).toContain("motion-safe:opacity-0");
    expect(screen.getByText("P1 task")).toBeTruthy();
  });

  it("shows the life area chip", () => {
    const task = makeTask({ title: "Area task", life_area: "work" });
    renderCard({ task });
    expect(screen.getByText("Work")).toBeInTheDocument();
  });
});
