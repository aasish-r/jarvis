// @vitest-environment jsdom
// happy-dom resolves `100vh` in calc() to a pixel value, so the max-height
// assertion below needs jsdom's pass-through of the raw calc expression.
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SlotEditor } from "../../components/SlotEditor";
import type { TimeBlockOut } from "../../types/planner";

function makeBlock(overrides: Partial<TimeBlockOut> = {}): TimeBlockOut {
  return {
    id: "slot-1",
    title: "Morning focus",
    starts_at: "2026-05-28T09:00:00",
    ends_at: "2026-05-28T10:00:00",
    block_type: "focus",
    source: "manual",
    status: "planned",
    life_area: "personal",
    effort_category: null,
    notes: null,
    tasks: [],
    ...overrides,
  };
}

describe("SlotEditor", () => {
  it("caps the editor height based on its anchor position", () => {
    render(
      <SlotEditor
        block={makeBlock()}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[]}
        onUpdate={vi.fn()}
        onDelete={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    expect(screen.getByRole("dialog", { name: "Edit slot" })).toHaveStyle(
      "max-height: calc(1rem + 100vh - 10px)",
    );
  });

  it("saves title, time, and block type changes", () => {
    const onUpdate = vi.fn();

    render(
      <SlotEditor
        block={makeBlock()}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[]}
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
    fireEvent.click(screen.getByRole("button", { name: "Work" }));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(onUpdate).toHaveBeenCalledWith("slot-1", {
      title: "Planner polish",
      starts_at: "2026-05-28T09:30:00",
      ends_at: "2026-05-28T10:30:00",
      block_type: "personal",
      life_area: "work",
      goal_id: null,
      task_ids: [],
      effort_category: null,
    });
  });

  it("requires a title before saving", () => {
    const onUpdate = vi.fn();

    render(
      <SlotEditor
        block={makeBlock()}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[]}
        onUpdate={onUpdate}
        onDelete={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText("Slot title"), {
      target: { value: " " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(
      screen.getByText("Name this slot before saving."),
    ).toBeInTheDocument();
    expect(onUpdate).not.toHaveBeenCalled();
  });

  it("deletes a slot from the editor", () => {
    const onDelete = vi.fn();

    render(
      <SlotEditor
        block={makeBlock()}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[]}
        onUpdate={vi.fn()}
        onDelete={onDelete}
        onClose={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Delete slot" }));

    expect(onDelete).toHaveBeenCalledWith("slot-1");
  });

  it("preselects linked tasks as chips and keeps existing on save", () => {
    const onUpdate = vi.fn();
    const linkedTask = {
      id: "task-9",
      title: "Refactor slots",
      priority: 2,
      effort_category: "deep_work" as const,
      goal_id: null,
      due_date: null,
      estimated_minutes: 30,
      completed_at: null,
    };

    render(
      <SlotEditor
        block={makeBlock({ tasks: [linkedTask] })}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[linkedTask]}
        onUpdate={onUpdate}
        onDelete={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    expect(
      screen.getByRole("button", { name: "Unlink Refactor slots" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(onUpdate).toHaveBeenCalledWith(
      "slot-1",
      expect.objectContaining({ task_ids: ["task-9"] }),
    );
  });

  it("derives effort_category from the first selected task", () => {
    const onUpdate = vi.fn();
    const newTask = {
      id: "task-42",
      title: "Run errands",
      priority: 3,
      effort_category: "errand" as const,
      goal_id: null,
      due_date: null,
      estimated_minutes: 20,
      completed_at: null,
    };

    render(
      <SlotEditor
        block={makeBlock({ block_type: "task", tasks: [] })}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[newTask]}
        onUpdate={onUpdate}
        onDelete={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Run errands/ }));
    fireEvent.change(screen.getByLabelText("Slot title"), {
      target: { value: "Errands" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(onUpdate).toHaveBeenCalledWith(
      "slot-1",
      expect.objectContaining({
        task_ids: ["task-42"],
        effort_category: "errand",
      }),
    );
  });

  it("warns when linked tasks have mixed life areas", () => {
    const workTask = {
      id: "task-1",
      title: "Work task",
      priority: 1,
      effort_category: "deep_work" as const,
      goal_id: null,
      due_date: null,
      estimated_minutes: 30,
      completed_at: null,
      life_area: "work" as const,
    };
    const personalTask = {
      id: "task-2",
      title: "Personal task",
      priority: 2,
      effort_category: "errand" as const,
      goal_id: null,
      due_date: null,
      estimated_minutes: 20,
      completed_at: null,
      life_area: "personal" as const,
    };

    render(
      <SlotEditor
        block={makeBlock({ tasks: [workTask] })}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[workTask, personalTask]}
        onUpdate={vi.fn()}
        onDelete={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Personal task/ }));

    expect(
      screen.getByText(
        "Linked tasks include both work and personal. This block is marked Personal.",
      ),
    ).toBeInTheDocument();
  });

  it("offers Resolve for a block that has ended and is unresolved", () => {
    const onResolve = vi.fn();
    const block = makeBlock({ status: "missed" });

    render(
      <SlotEditor
        block={block}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[]}
        onUpdate={vi.fn()}
        onDelete={vi.fn()}
        onResolve={onResolve}
        onClose={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Resolve" }));

    expect(onResolve).toHaveBeenCalledWith(block);
  });

  it("hides Resolve for a done block and for one that has not ended", () => {
    render(
      <SlotEditor
        block={makeBlock({ status: "done" })}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[]}
        onUpdate={vi.fn()}
        onDelete={vi.fn()}
        onResolve={vi.fn()}
        onClose={vi.fn()}
      />,
    );
    expect(screen.queryByRole("button", { name: "Resolve" })).toBeNull();
  });

  it("hides Resolve for a block that has not ended yet", () => {
    render(
      <SlotEditor
        block={makeBlock({
          status: "planned",
          starts_at: "2099-01-01T09:00:00",
          ends_at: "2099-01-01T10:00:00",
        })}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        goals={[]}
        tasks={[]}
        onUpdate={vi.fn()}
        onDelete={vi.fn()}
        onResolve={vi.fn()}
        onClose={vi.fn()}
      />,
    );
    expect(screen.queryByRole("button", { name: "Resolve" })).toBeNull();
  });
});
