import { act, renderHook } from "@testing-library/react";
import type { FormEvent } from "react";
import { describe, expect, it, vi } from "vitest";
import { useSlotForm } from "../../hooks/useSlotForm";
import type { RecurrenceInput, TimeBlockOut } from "../../types/planner";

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
