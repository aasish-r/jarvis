import { DndContext } from "@dnd-kit/core";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TimeGrid } from "../../components/TimeGrid";
import type { PlannerTaskSummary, PlannerTimeBlock } from "../../types/api";

Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

const task: PlannerTaskSummary = {
  id: "task-1",
  title: "Write launch notes",
  priority: 2,
  goal_id: null,
  due_date: null,
  effort_category: "deep_work",
  estimated_minutes: 45,
  completed_at: null,
};

describe("TimeGrid manual slot creation", () => {
  it("creates a focus slot from an empty grid row with a linked task", () => {
    const onCreateSlot = vi.fn();

    render(
      <DndContext>
        <TimeGrid
          scheduledBlocks={[]}
          gcalEvents={[]}
          selectedDate="2026-05-28"
          unscheduledTasks={[task]}
          onCreateSlot={onCreateSlot}
        />
      </DndContext>,
    );

    fireEvent.pointerDown(screen.getByLabelText("09:00 to 09:30"));
    fireEvent.pointerEnter(screen.getByLabelText("10:00 to 10:30"));
    fireEvent.pointerUp(screen.getByLabelText("10:00 to 10:30"));
    fireEvent.change(screen.getByLabelText("Slot title"), {
      target: { value: "Morning focus" },
    });
    fireEvent.click(screen.getByLabelText("Link Write launch notes"));
    fireEvent.click(screen.getByRole("button", { name: "Create slot" }));

    expect(onCreateSlot).toHaveBeenCalledWith({
      block_type: "focus",
      source: "manual",
      title: "Morning focus",
      starts_at: "2026-05-28T09:00:00",
      ends_at: "2026-05-28T10:30:00",
      task_ids: ["task-1"],
      effort_category: "deep_work",
    });
  });

  it("shows the block type tag for manual personal slots", () => {
    const personalBlock: PlannerTimeBlock = {
      id: "slot-1",
      title: "Dinner",
      starts_at: "2026-05-28T18:00:00",
      ends_at: "2026-05-28T18:30:00",
      block_type: "personal",
      source: "manual",
      status: "planned",
      effort_category: null,
      notes: "Dinner",
      tasks: [],
    };

    render(
      <DndContext>
        <TimeGrid
          scheduledBlocks={[personalBlock]}
          gcalEvents={[]}
          selectedDate="2026-05-28"
        />
      </DndContext>,
    );

    expect(screen.getByText("Personal")).toBeInTheDocument();
  });
});
