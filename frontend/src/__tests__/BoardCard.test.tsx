import { DndContext } from "@dnd-kit/core";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BoardCard } from "../components/BoardCard";
import { TaskSelectionProvider } from "../contexts/TaskSelectionContext";
import { taskBorder } from "../lib/taskPresentation";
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

function renderCardWithSelection(
  task: TaskResponse,
  selectedIds: Set<string> = new Set(),
) {
  const onToggle = vi.fn();
  const onOpen = vi.fn();
  const { container } = render(
    <DndContext>
      <TaskSelectionProvider
        selectedIds={selectedIds}
        onToggle={onToggle}
        onClear={vi.fn()}
      >
        <BoardCard task={task} column="in_progress" onOpen={onOpen} />
      </TaskSelectionProvider>
    </DndContext>,
  );
  return { container, onToggle, onOpen };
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

describe("BoardCard left-edge decoration (shared taskBorder)", () => {
  it("marks an overdue scheduled task with the shared thin red edge", () => {
    const task = makeTask({
      status: "scheduled",
      scheduled_date: "2000-01-01",
    });
    const { container } = renderCard({ task, column: "scheduled" });

    expect(findCardWrapper(container).className).toContain(
      taskBorder(task, { weight: "thin", overdue: true }),
    );
  });

  it("gives a high-priority task the shared thin red edge", () => {
    const task = makeTask({ priority: 1 });
    const { container } = renderCard({ task });

    expect(findCardWrapper(container).className).toContain(
      taskBorder(task, { weight: "thin" }),
    );
  });

  it("gives an AI-suggested task the shared thin gold edge", () => {
    const task = makeTask({ priority: 3, ai_reasoning: "because" });
    const { container } = renderCard({ task });

    expect(findCardWrapper(container).className).toContain(
      taskBorder(task, { weight: "thin" }),
    );
    expect(findCardWrapper(container).className).toContain(
      "border-l-accent-umber",
    );
  });

  it("leaves an ordinary task with no edge", () => {
    const task = makeTask({ priority: 3 });
    const { container } = renderCard({ task });

    expect(taskBorder(task, { weight: "thin" })).toBe("");
    expect(findCardWrapper(container).className).not.toContain("border-l-");
  });
});

describe("BoardCard selection", () => {
  it("always renders a selection check, with no select mode to enter", () => {
    renderCardWithSelection(makeTask({ title: "Pick me" }));

    expect(
      screen.getByRole("button", { name: "Select Pick me" }),
    ).toBeInTheDocument();
  });

  it("toggles selection from the check without opening the detail", () => {
    const task = makeTask({ id: "t-9", title: "Pick me" });
    const { onToggle, onOpen } = renderCardWithSelection(task);

    fireEvent.click(screen.getByRole("button", { name: "Select Pick me" }));

    expect(onToggle).toHaveBeenCalledWith("t-9");
    expect(onOpen).not.toHaveBeenCalled();
  });

  it("marks a selected card's check as pressed", () => {
    renderCardWithSelection(
      makeTask({ id: "t-9", title: "Pick me" }),
      new Set(["t-9"]),
    );

    expect(
      screen.getByRole("button", { name: "Deselect Pick me" }),
    ).toHaveAttribute("aria-pressed", "true");
  });

  it("keeps drag enabled even with items selected", () => {
    const { container } = renderCardWithSelection(
      makeTask({ title: "Drag me" }),
      new Set(["t-9"]),
    );

    expect(findCardWrapper(container)).toHaveAttribute(
      "aria-disabled",
      "false",
    );
  });

  it("still opens the detail on a plain card click", () => {
    const task = makeTask({ title: "Open me" });
    const { onOpen } = renderCardWithSelection(task);

    fireEvent.click(screen.getByText("Open me"), { detail: 1 });

    expect(onOpen).toHaveBeenCalledWith(task);
  });
});

describe("BoardCard recurring badges", () => {
  it("keeps the shared repeat badge for a recurring occurrence", () => {
    renderCard({ task: makeTask({ repeat_label: "Daily" }) });

    expect(screen.getByLabelText("Repeats Daily")).toBeInTheDocument();
  });

  it("never renders a Missed badge: Missed rows are skipped, not on the board", () => {
    renderCard({
      task: makeTask({
        status: "skipped",
        missed: true,
        repeat_label: "Daily",
      }),
    });

    expect(screen.queryByText("Missed")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Repeats Daily")).toBeInTheDocument();
  });
});
