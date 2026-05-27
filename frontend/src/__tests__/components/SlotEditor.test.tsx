import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SlotEditor } from "../../components/SlotEditor";
import type { PlannerTimeBlock } from "../../types/api";

function makeBlock(overrides: Partial<PlannerTimeBlock> = {}): PlannerTimeBlock {
  return {
    id: "slot-1",
    title: "Morning focus",
    starts_at: "2026-05-28T09:00:00",
    ends_at: "2026-05-28T10:00:00",
    block_type: "focus",
    source: "manual",
    status: "planned",
    effort_category: null,
    notes: null,
    tasks: [],
    ...overrides,
  };
}

describe("SlotEditor", () => {
  it("saves title, time, and block type changes", () => {
    const onUpdate = vi.fn();

    render(
      <SlotEditor
        block={makeBlock()}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        onUpdate={onUpdate}
        onDelete={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText("Slot title"), {
      target: { value: "Planner polish" },
    });
    fireEvent.change(screen.getByLabelText("Start time"), {
      target: { value: "09:30" },
    });
    fireEvent.change(screen.getByLabelText("End time"), {
      target: { value: "10:30" },
    });
    fireEvent.change(screen.getByLabelText("Slot type"), {
      target: { value: "personal" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(onUpdate).toHaveBeenCalledWith("slot-1", {
      title: "Planner polish",
      starts_at: "2026-05-28T09:30:00",
      ends_at: "2026-05-28T10:30:00",
      block_type: "personal",
      effort_category: null,
    });
  });

  it("requires a title before saving", () => {
    const onUpdate = vi.fn();

    render(
      <SlotEditor
        block={makeBlock()}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        onUpdate={onUpdate}
        onDelete={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText("Slot title"), {
      target: { value: " " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(screen.getByText("Name this slot before saving.")).toBeInTheDocument();
    expect(onUpdate).not.toHaveBeenCalled();
  });

  it("deletes a slot from the editor", () => {
    const onDelete = vi.fn();

    render(
      <SlotEditor
        block={makeBlock()}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        onUpdate={vi.fn()}
        onDelete={onDelete}
        onClose={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Delete slot" }));

    expect(onDelete).toHaveBeenCalledWith("slot-1");
  });
});
