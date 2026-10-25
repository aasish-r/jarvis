import { act, renderHook } from "@testing-library/react";
import type { FormEvent } from "react";
import { describe, expect, it, vi } from "vitest";
import { useSlotForm } from "../../hooks/useSlotForm";
import type {
  RecurrenceInput,
  TaskSummaryOut,
  TimeBlockOut,
} from "../../types/planner";

function submitEvent(): FormEvent {
  return { preventDefault: vi.fn() } as unknown as FormEvent;
}

function makeBlock(overrides: Partial<TimeBlockOut> = {}): TimeBlockOut {
  return {
    id: "slot-1",
    title: "Morning writing",
    starts_at: "2026-09-21T09:00:00",
    ends_at: "2026-09-21T10:00:00",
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

const weekly: RecurrenceInput = {
  freq: "weekly",
  interval: 1,
  weekdays: [0, 2, 4],
  month_day: null,
  until: "2026-12-20",
  count: null,
};

function makeTask(overrides: Partial<TaskSummaryOut> = {}): TaskSummaryOut {
  return {
    id: "task-1",
    title: "Write intro",
    priority: 2,
    effort_category: null,
    goal_id: null,
    life_area: "personal",
    due_date: null,
    estimated_minutes: null,
    completed_at: null,
    ...overrides,
  };
}

describe("useSlotForm recurrence payload", () => {
  it("sends the rule and drops linked tasks on create", async () => {
    const onCreate = vi.fn();
    const { result } = renderHook(() =>
      useSlotForm({
        mode: "create",
        tasks: [],
        selectedDate: "2026-09-21",
        initialStartTime: "09:00",
        initialEndTime: "10:00",
        onCreate,
        onClose: vi.fn(),
      }),
    );

    act(() => {
      result.current.setTitle("Morning writing");
      result.current.setRecurrence(weekly);
    });
    await act(async () => {
      await result.current.handleSubmit(submitEvent());
    });

    expect(onCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        title: "Morning writing",
        task_ids: [],
        recurrence: weekly,
      }),
    );
    expect(result.current.recurrence).toEqual(weekly);
  });

  it("omits recurrence entirely for a one-off create", async () => {
    const onCreate = vi.fn();
    const { result } = renderHook(() =>
      useSlotForm({
        mode: "create",
        tasks: [],
        selectedDate: "2026-09-21",
        initialStartTime: "09:00",
        initialEndTime: "10:00",
        onCreate,
        onClose: vi.fn(),
      }),
    );

    act(() => result.current.setTitle("One-off"));
    await act(async () => {
      await result.current.handleSubmit(submitEvent());
    });

    expect(onCreate).toHaveBeenCalledTimes(1);
    expect(onCreate.mock.calls[0][0]).not.toHaveProperty("recurrence");
  });

  it("adds the rule to a standalone edit without a scope question", async () => {
    const onUpdate = vi.fn();
    const { result } = renderHook(() =>
      useSlotForm({
        mode: "edit",
        tasks: [],
        block: makeBlock(),
        onUpdate,
        onClose: vi.fn(),
      }),
    );

    act(() => result.current.setRecurrence(weekly));
    await act(async () => {
      await result.current.handleSubmit(submitEvent());
    });

    expect(onUpdate).toHaveBeenCalledWith(
      "slot-1",
      expect.objectContaining({ recurrence: weekly }),
    );
    const payload = onUpdate.mock.calls[0][1];
    expect(payload).not.toHaveProperty("scope");
    expect(payload).not.toHaveProperty("clear_recurrence");
  });

  it("asks for a scope and forwards it on a series occurrence", async () => {
    const onUpdate = vi.fn();
    const onClose = vi.fn();
    const requestScope = vi.fn().mockResolvedValue("following");
    const { result } = renderHook(() =>
      useSlotForm({
        mode: "edit",
        tasks: [],
        block: makeBlock({ series_id: "series-1", recurrence: weekly }),
        onUpdate,
        requestScope,
        onClose,
      }),
    );

    act(() => result.current.setTitle("Renamed series"));
    await act(async () => {
      await result.current.handleSubmit(submitEvent());
    });

    expect(requestScope).toHaveBeenCalledTimes(1);
    expect(onUpdate).toHaveBeenCalledWith(
      "slot-1",
      expect.objectContaining({
        scope: "following",
        occurrence_date: "2026-09-21",
        recurrence: weekly,
      }),
    );
    expect(onClose).toHaveBeenCalled();
  });

  it("keeps the editor open when the scope question is dismissed", async () => {
    const onUpdate = vi.fn();
    const onClose = vi.fn();
    const { result } = renderHook(() =>
      useSlotForm({
        mode: "edit",
        tasks: [],
        block: makeBlock({ series_id: "series-1", recurrence: weekly }),
        onUpdate,
        requestScope: vi.fn().mockResolvedValue(null),
        onClose,
      }),
    );

    await act(async () => {
      await result.current.handleSubmit(submitEvent());
    });

    expect(onUpdate).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("asks to clear the recurrence when a series slot is detached", async () => {
    const onUpdate = vi.fn();
    const { result } = renderHook(() =>
      useSlotForm({
        mode: "edit",
        tasks: [],
        block: makeBlock({ series_id: "series-1", recurrence: weekly }),
        onUpdate,
        requestScope: vi.fn().mockResolvedValue("this"),
        onClose: vi.fn(),
      }),
    );

    act(() => result.current.setRecurrence(null));
    await act(async () => {
      await result.current.handleSubmit(submitEvent());
    });

    expect(onUpdate).toHaveBeenCalledWith(
      "slot-1",
      expect.objectContaining({ clear_recurrence: true, scope: "this" }),
    );
    const payload = onUpdate.mock.calls[0][1];
    expect(payload).not.toHaveProperty("recurrence");
  });

  it("rejects an invalid rule before writing", async () => {
    const onCreate = vi.fn();
    const { result } = renderHook(() =>
      useSlotForm({
        mode: "create",
        tasks: [],
        selectedDate: "2026-09-21",
        initialStartTime: "09:00",
        initialEndTime: "10:00",
        onCreate,
        onClose: vi.fn(),
      }),
    );

    act(() => {
      result.current.setTitle("Bad repeat");
      result.current.setRecurrence({ ...weekly, weekdays: [] });
    });
    await act(async () => {
      await result.current.handleSubmit(submitEvent());
    });

    expect(result.current.error).toBe("Pick at least one weekday.");
    expect(onCreate).not.toHaveBeenCalled();
  });
});

describe("useSlotForm occurrence task content", () => {
  it("saves a task-only change on a series occurrence through the plain update", async () => {
    const task = makeTask();
    const onUpdate = vi.fn();
    const onClose = vi.fn();
    const requestScope = vi.fn().mockResolvedValue("this");
    const { result } = renderHook(() =>
      useSlotForm({
        mode: "edit",
        tasks: [task],
        block: makeBlock({
          series_id: "series-1",
          recurrence: weekly,
          tasks: [task],
        }),
        onUpdate,
        requestScope,
        onClose,
      }),
    );

    act(() => result.current.setSelectedTaskIds([]));
    await act(async () => {
      await result.current.handleSubmit(submitEvent());
    });

    expect(requestScope).not.toHaveBeenCalled();
    expect(onUpdate).toHaveBeenCalledWith("slot-1", {
      title: "Morning writing",
      task_ids: [],
    });
    expect(onClose).toHaveBeenCalled();
  });

  it("does not unlink a series occurrence's tasks on a metadata-only edit", async () => {
    const task = makeTask();
    const onUpdate = vi.fn();
    const { result } = renderHook(() =>
      useSlotForm({
        mode: "edit",
        tasks: [task],
        block: makeBlock({
          series_id: "series-1",
          recurrence: weekly,
          tasks: [task],
        }),
        onUpdate,
        requestScope: vi.fn().mockResolvedValue("all"),
        onClose: vi.fn(),
      }),
    );

    act(() => result.current.setTitle("Renamed series"));
    await act(async () => {
      await result.current.handleSubmit(submitEvent());
    });

    const payload = onUpdate.mock.calls[0][1];
    expect(payload).toEqual(
      expect.objectContaining({ scope: "all", recurrence: weekly }),
    );
    expect(payload).not.toHaveProperty("task_ids");
  });

  it("keeps a derived-goal occurrence's task-only save on the plain path", async () => {
    const first = makeTask({ id: "task-1", goal_id: "goal-7" });
    const second = makeTask({
      id: "task-2",
      title: "Review PR",
      goal_id: "goal-7",
    });
    const onUpdate = vi.fn();
    const requestScope = vi.fn().mockResolvedValue("this");
    const { result } = renderHook(() =>
      useSlotForm({
        mode: "edit",
        tasks: [first, second],
        // The occurrence's goal is derived from its tasks (the block carries no
        // goal of its own), so the write's effective goal moves with the task
        // edit and is not a metadata change.
        block: makeBlock({
          series_id: "series-1",
          recurrence: weekly,
          tasks: [first],
        }),
        onUpdate,
        requestScope,
        onClose: vi.fn(),
      }),
    );

    act(() => result.current.setSelectedTaskIds(["task-1", "task-2"]));
    await act(async () => {
      await result.current.handleSubmit(submitEvent());
    });

    expect(requestScope).not.toHaveBeenCalled();
    expect(onUpdate).toHaveBeenCalledWith("slot-1", {
      title: "Morning writing",
      task_ids: ["task-1", "task-2"],
    });
  });

  it("offers the picker for a recurring occurrence but not for a new repeat", () => {
    const edit = renderHook(() =>
      useSlotForm({
        mode: "edit",
        tasks: [],
        block: makeBlock({ series_id: "series-1", recurrence: weekly }),
        onUpdate: vi.fn(),
        onClose: vi.fn(),
      }),
    );
    expect(edit.result.current.canLinkTasks).toBe(true);

    const create = renderHook(() =>
      useSlotForm({
        mode: "create",
        tasks: [],
        selectedDate: "2026-09-21",
        initialStartTime: "09:00",
        initialEndTime: "10:00",
        onCreate: vi.fn(),
        onClose: vi.fn(),
      }),
    );
    expect(create.result.current.canLinkTasks).toBe(true);
    act(() => create.result.current.setRecurrence(weekly));
    expect(create.result.current.canLinkTasks).toBe(false);
  });
});
