import { DndContext } from "@dnd-kit/core";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { completeTask } from "../api/tasks";
import { TaskCard } from "../components/TaskCard";
import { TaskSelectionProvider } from "../contexts/TaskSelectionContext";
import { taskBorder } from "../lib/taskPresentation";
import type { TaskResponse } from "../types/tasks";

vi.mock("../api/tasks", () => ({
  completeTask: vi.fn(),
}));

function makeTask(overrides: Partial<TaskResponse>): TaskResponse {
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

function renderCardWithSelection(
  task: TaskResponse,
  selectedIds: Set<string> = new Set(),
) {
  const onToggle = vi.fn();
  const onOpenDetail = vi.fn();
  const { container } = render(
    <DndContext>
      <TaskSelectionProvider
        selectedIds={selectedIds}
        onToggle={onToggle}
        onClear={vi.fn()}
      >
        <TaskCard task={task} onUpdate={vi.fn()} onOpenDetail={onOpenDetail} />
      </TaskSelectionProvider>
    </DndContext>,
  );
  return { container, onToggle, onOpenDetail };
}

function findCardWrapper(container: HTMLElement, title: string): HTMLElement {
  const titleEl = screen.getByText(title);
  // wrapper has role="button" + tabIndex=0; walk up to it
  let node: HTMLElement | null = titleEl;
  while (node && node !== container) {
    if (node.getAttribute("role") === "button" && node.tabIndex === 0) {
      return node;
    }
    node = node.parentElement;
  }
  throw new Error("could not find TaskCard wrapper");
}

describe("TaskCard completion animation (Phase 6 Plan 03)", () => {
  it("done card receives order=9999 and motion-safe transition classes", () => {
    const task = makeTask({ status: "done", title: "Completed task" });
    const { container } = renderCard(task);

    const card = findCardWrapper(container, "Completed task");
    expect(card.style.order).toBe("9999");
    expect(card.className).toContain("motion-safe:transition-all");
    expect(card.className).toContain("motion-safe:duration-300");
  });

  it("scheduled (non-done) card has order=0 and no completion transition classes", () => {
    const task = makeTask({ status: "scheduled", title: "Pending task" });
    const { container } = renderCard(task);

    const card = findCardWrapper(container, "Pending task");
    expect(card.style.order).toBe("0");
    expect(card.className).not.toContain("motion-safe:duration-300");
  });

  it("preserves opacity-50 + line-through styling on done state", () => {
    const task = makeTask({ status: "done", title: "Strike-through task" });
    const { container } = renderCard(task);

    const card = findCardWrapper(container, "Strike-through task");
    expect(card.className).toContain("opacity-50");

    const title = screen.getByText("Strike-through task");
    expect(title.className).toContain("line-through");
  });
});

describe("TaskCard left-edge decoration (shared taskBorder)", () => {
  it("gives a high-priority task the shared thick red edge", () => {
    const task = makeTask({ priority: 1, title: "High priority" });
    const { container } = renderCard(task);

    expect(findCardWrapper(container, "High priority").className).toContain(
      taskBorder(task),
    );
  });

  it("gives an AI-suggested task the shared gold edge and edit background", () => {
    const task = makeTask({ priority: 3, ai_reasoning: "because" });
    const { container } = renderCard(task);

    expect(findCardWrapper(container, task.title).className).toContain(
      taskBorder(task),
    );
    expect(taskBorder(task)).toBe(
      "border-l-[3px] border-l-accent-umber bg-bg-edit",
    );
  });
});

describe("TaskCard completion refresh", () => {
  it("refreshes the week when the completion response is lost after the write persisted", async () => {
    vi.mocked(completeTask).mockRejectedValueOnce(new Error("500"));
    const onUpdate = vi.fn();
    const task = makeTask({ status: "scheduled", title: "Persisted task" });
    const { container } = render(
      <DndContext>
        <TaskCard task={task} onUpdate={onUpdate} onOpenDetail={vi.fn()} />
      </DndContext>,
    );

    const checkbox = container.querySelector("button") as HTMLButtonElement;
    fireEvent.click(checkbox);

    await waitFor(() => expect(onUpdate).toHaveBeenCalledTimes(1));
  });
});

describe("TaskCard selection", () => {
  it("always renders a selection check, with no select mode to enter", () => {
    renderCardWithSelection(makeTask({ title: "Pick me" }));

    expect(
      screen.getByRole("button", { name: "Select Pick me" }),
    ).toBeInTheDocument();
  });

  it("toggles selection from the check without opening the detail", () => {
    const task = makeTask({ id: "t-9", title: "Pick me" });
    const { onToggle, onOpenDetail } = renderCardWithSelection(task);

    fireEvent.click(screen.getByRole("button", { name: "Select Pick me" }));

    expect(onToggle).toHaveBeenCalledWith("t-9");
    expect(onOpenDetail).not.toHaveBeenCalled();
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

  it("keeps drag-to-schedule enabled even with items selected", () => {
    const { container } = renderCardWithSelection(
      makeTask({ title: "Drag me" }),
      new Set(["t-9"]),
    );

    expect(findCardWrapper(container, "Drag me")).toHaveAttribute(
      "aria-disabled",
      "false",
    );
  });

  it("still opens the detail on a plain card click", () => {
    const task = makeTask({ title: "Open me" });
    const { onOpenDetail } = renderCardWithSelection(task);

    fireEvent.click(screen.getByText("Open me"), { detail: 1 });

    expect(onOpenDetail).toHaveBeenCalledWith(task);
  });
});
