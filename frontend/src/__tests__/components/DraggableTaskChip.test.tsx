import { DndContext } from "@dnd-kit/core";
import {
  SortableContext,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DraggableTaskChip } from "../../components/DraggableTaskChip";
import type { TaskResponse } from "../../types/tasks";

function makeTask(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return {
    id: "t-1",
    user_id: "u1",
    reference_number: 1000,
    title: "Task",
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

describe("DraggableTaskChip", () => {
  it("shows the life area chip", () => {
    const task = makeTask({ title: "Move me", life_area: "work" });
    render(
      <DndContext>
        <SortableContext
          items={["chip-1"]}
          strategy={verticalListSortingStrategy}
        >
          <DraggableTaskChip
            task={task}
            dragId="chip-1"
            dragData={{ type: "backlog", task }}
            onClick={() => {}}
          />
        </SortableContext>
      </DndContext>,
    );

    expect(screen.getByText("Work")).toBeInTheDocument();
  });
});
