import { act, renderHook } from "@testing-library/react";
import type { FormEvent } from "react";
import { describe, expect, it, vi } from "vitest";
import {
  computeEditorPosition,
  computePopoverPosition,
  useSlotForm,
} from "../../hooks/useSlotForm";
import type { TaskSummaryOut, TimeBlockOut } from "../../types/planner";

function submitEvent(): FormEvent {
  return { preventDefault: vi.fn() } as unknown as FormEvent;
}

function makeBlock(
  overrides: Partial<TimeBlockOut> = {},
): TimeBlockOut {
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

function makeTask(
  overrides: Partial<TaskSummaryOut> = {},
): TaskSummaryOut {
  return {
    id: "task-1",
    title: "Write launch notes",
    priority: 2,
    effort_category: "deep_work",
    goal_id: null,
    due_date: null,
    estimated_minutes: 45,
    completed_at: null,
    life_area: "work",
    ...overrides,
  };
}

describe("useSlotForm shared rules", () => {
  it("requires a normalized title before submitting", async () => {
    const onCreate = vi.fn();
    const { result } = renderHook(() =>
      useSlotForm({
        tasks: [],
        selectedDate: "2026-05-28",
        initialStartTime: "09:00",
        initialEndTime: "10:00",
        mode: "create",
        onCreate,
        onClose: vi.fn(),
      }),
    );

    act(() => result.current.setTitle(" "));
    await act(async () => {
      await result.current.handleSubmit(submitEvent());
    });

    expect(result.current.error).toBe("Name this slot before saving.");
    expect(onCreate).not.toHaveBeenCalled();
  });

  it("rejects an end time that is not after the start time", async () => {
    const onCreate = vi.fn();
    const { result } = renderHook(() =>
      useSlotForm({
        tasks: [],
        selectedDate: "2026-05-28",
        initialStartTime: "09:00",
        initialEndTime: "10:00",
        mode: "create",
        onCreate,
        onClose: vi.fn(),
      }),
    );

    act(() => {
      result.current.setTitle("Bad slot");
      result.current.setEndTime("08:00");
    });
    await act(async () => {
      await result.current.handleSubmit(submitEvent());
    });

    expect(result.current.error).toBe("End time must be after start time.");
    expect(onCreate).not.toHaveBeenCalled();
  });

  it("always derives effort_category for create, regardless of block type", async () => {
    const onCreate = vi.fn();
    const task = makeTask();
    const { result } = renderHook(() =>
      useSlotForm({
        tasks: [task],
        selectedDate: "2026-05-28",
        initialStartTime: "09:00",
        initialEndTime: "10:00",
        mode: "create",
        onCreate,
        onClose: vi.fn(),
      }),
    );

    act(() => {
      result.current.setTitle("Morning focus");
      result.current.setSelectedTaskIds([task.id]);
    });
    await act(async () => {
      await result.current.handleSubmit(submitEvent());
    });

    expect(onCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        block_type: "focus",
        source: "manual",
        life_area: "work",
        task_ids: ["task-1"],
        effort_category: "deep_work",
      }),
    );
  });

  it("strips effort_category on edit unless the block type is task", async () => {
    const onUpdate = vi.fn();
    const task = makeTask();
    const { result } = renderHook(() =>
      useSlotForm({
        tasks: [task],
        mode: "edit",
        block: makeBlock({ block_type: "focus" }),
        onUpdate,
        onClose: vi.fn(),
      }),
    );

    act(() => result.current.setSelectedTaskIds([task.id]));
    await act(async () => {
      await result.current.handleSubmit(submitEvent());
    });

    expect(onUpdate).toHaveBeenCalledWith(
      "slot-1",
      expect.objectContaining({ effort_category: null, task_ids: ["task-1"] }),
    );
  });

  it("warns on mixed linked life areas and resolves against the block area", () => {
    const workTask = makeTask({ id: "task-1", life_area: "work" });
    const personalTask = makeTask({
      id: "task-2",
      life_area: "personal",
      effort_category: "errand",
    });
    const { result } = renderHook(() =>
      useSlotForm({
        tasks: [workTask, personalTask],
        mode: "edit",
        block: makeBlock({ tasks: [workTask] }),
        onUpdate: vi.fn(),
        onClose: vi.fn(),
      }),
    );

    act(() => result.current.setSelectedTaskIds(["task-1", "task-2"]));

    expect(result.current.hasMixedLinkedLifeAreas).toBe(true);
    expect(result.current.resolvedLifeArea).toBe("personal");
  });

  it("auto-derives and locks the goal when all linked tasks share one goal", () => {
    const taskA = makeTask({ id: "task-1", goal_id: "goal-7" });
    const taskB = makeTask({ id: "task-2", goal_id: "goal-7" });
    const { result } = renderHook(() =>
      useSlotForm({
        tasks: [taskA, taskB],
        mode: "edit",
        block: makeBlock(),
        onUpdate: vi.fn(),
        onClose: vi.fn(),
      }),
    );

    act(() => result.current.setSelectedTaskIds(["task-1", "task-2"]));

    expect(result.current.autoDerivedGoalId).toBe("goal-7");
    expect(result.current.isGoalReadOnly).toBe(true);
    expect(result.current.effectiveGoalId).toBe("goal-7");
  });
});

describe("slot form position helpers", () => {
  it("keeps the initial editor style while unmeasured", () => {
    const style = computeEditorPosition(
      { height: 0 } as DOMRect,
      { top: 10, left: 10, width: 100 },
      768,
    );

    expect(style).toBeNull();
  });

  it("clamps the create popover above the viewport bottom", () => {
    const style = computePopoverPosition(
      { bottom: 900 } as DOMRect,
      null,
      768,
    );

    expect(style).toEqual(
      expect.objectContaining({ bottom: 0, maxHeight: "calc(100vh - 32px)" }),
    );
  });
});
