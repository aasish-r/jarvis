import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  blockToSlotRequest,
  useSuggestedPlan,
} from "../../hooks/useSuggestedPlan";
import type { SuggestedPlan } from "../../types/planner";

const mocks = vi.hoisted(() => ({
  suggestPlan: vi.fn(),
  createSlot: vi.fn(async () => ({ id: "slot-1" })),
}));

vi.mock("../../api/planner", () => ({
  suggestPlan: mocks.suggestPlan,
  createSlot: mocks.createSlot,
}));

const plan: SuggestedPlan = {
  date: "2026-05-28",
  blocks: [
    {
      starts_at: "09:00",
      ends_at: "09:30",
      block_type: "task",
      life_area: "work",
      task_ids: ["task-1"],
    },
    {
      starts_at: "11:30",
      ends_at: "12:00",
      block_type: "task",
      life_area: "personal",
      task_ids: ["task-2"],
    },
  ],
  skipped_tasks: [{ task_id: "task-3", reasoning: "No room left today." }],
};

function makeWrapper() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    );
  };
}

function renderPlan(date = "2026-05-28") {
  return renderHook(({ day }) => useSuggestedPlan(day), {
    wrapper: makeWrapper(),
    initialProps: { day: date },
  });
}

async function loadPlan(
  result: { current: ReturnType<typeof useSuggestedPlan> },
  taskIds?: string[],
) {
  await act(async () => {
    result.current.suggest(taskIds);
  });
  await waitFor(() => expect(result.current.plan).not.toBeNull());
}

beforeEach(() => {
  mocks.suggestPlan.mockReset();
  mocks.createSlot.mockReset();
  mocks.suggestPlan.mockResolvedValue(plan);
});

describe("useSuggestedPlan", () => {
  it("asks the server for one suggestion with the board's ordered task ids", async () => {
    const { result } = renderPlan();

    await loadPlan(result, ["task-2", "task-1"]);

    expect(mocks.suggestPlan).toHaveBeenCalledWith("2026-05-28", [
      "task-2",
      "task-1",
    ]);
    expect(result.current.plan).toEqual(plan);
    expect(result.current.blockStatuses).toEqual({
      0: "pending",
      1: "pending",
    });
    // A suggestion is a read: nothing is placed on arrival.
    expect(mocks.createSlot).not.toHaveBeenCalled();
  });

  it("accepts one block through the normal slot-create path", async () => {
    const { result } = renderPlan();
    await loadPlan(result);

    await act(async () => {
      await result.current.acceptBlock(0);
    });

    expect(mocks.createSlot).toHaveBeenCalledWith({
      block_type: "task",
      source: "ai",
      starts_at: "2026-05-28T09:00:00",
      ends_at: "2026-05-28T09:30:00",
      life_area: "work",
      task_ids: ["task-1"],
    });
    expect(result.current.blockStatuses[0]).toBe("accepted");
  });

  it("still marks the block accepted when the slot write fails", async () => {
    mocks.createSlot.mockRejectedValueOnce(new Error("boom"));
    const { result } = renderPlan();
    await loadPlan(result);

    await act(async () => {
      await result.current.acceptBlock(1);
    });

    expect(result.current.blockStatuses[1]).toBe("accepted");
  });

  it("re-times a moved suggestion and accepts the moved window", async () => {
    const { result } = renderPlan();
    await loadPlan(result);

    act(() => {
      result.current.moveSuggestedBlock(0, "14:00");
    });

    expect(result.current.plan?.blocks[0]).toMatchObject({
      starts_at: "14:00",
      ends_at: "14:30",
    });
    // Moving a suggestion is local state: nothing is booked until accept.
    expect(mocks.createSlot).not.toHaveBeenCalled();

    await act(async () => {
      await result.current.acceptBlock(0);
    });

    expect(mocks.createSlot).toHaveBeenCalledWith(
      expect.objectContaining({
        starts_at: "2026-05-28T14:00:00",
        ends_at: "2026-05-28T14:30:00",
        task_ids: ["task-1"],
      }),
    );
  });

  it("rejects one block without writing a slot", async () => {
    const { result } = renderPlan();
    await loadPlan(result);

    act(() => {
      result.current.rejectBlock(0);
    });

    expect(result.current.blockStatuses[0]).toBe("rejected");
    expect(mocks.createSlot).not.toHaveBeenCalled();
  });

  it("approves every still-pending block on Approve All", async () => {
    const { result } = renderPlan();
    await loadPlan(result);

    await act(async () => {
      result.current.rejectBlock(0);
    });
    expect(mocks.createSlot).not.toHaveBeenCalled();

    await act(async () => {
      await result.current.approveAll();
    });

    // Only the pending block 1 is written; the rejected block 0 is not.
    expect(mocks.createSlot).toHaveBeenCalledTimes(1);
    expect(mocks.createSlot).toHaveBeenCalledWith(
      expect.objectContaining({
        starts_at: "2026-05-28T11:30:00",
        task_ids: ["task-2"],
      }),
    );
    expect(result.current.blockStatuses).toEqual({
      0: "rejected",
      1: "accepted",
    });
  });

  it("rejects every pending block on Reject All without writing slots", async () => {
    const { result } = renderPlan();
    await loadPlan(result);

    act(() => {
      result.current.rejectAll();
    });

    expect(result.current.blockStatuses).toEqual({
      0: "rejected",
      1: "rejected",
    });
    expect(mocks.createSlot).not.toHaveBeenCalled();
  });

  it("surfaces a retryable error and leaves no plan behind", async () => {
    mocks.suggestPlan.mockRejectedValueOnce(new Error("offline"));
    const { result } = renderPlan();

    await act(async () => {
      result.current.suggest(["task-1"]);
    });

    await waitFor(() =>
      expect(result.current.suggestError).toBeInstanceOf(Error),
    );
    expect(result.current.plan).toBeNull();
  });

  it("discards a suggestion when the selected day changes", async () => {
    const { result, rerender } = renderPlan("2026-05-28");
    await loadPlan(result);

    rerender({ day: "2026-05-29" });

    await waitFor(() => expect(result.current.plan).toBeNull());
    expect(result.current.blockStatuses).toEqual({});
  });
});

describe("blockToSlotRequest", () => {
  it("carries life_area and task ids into the create request", () => {
    expect(
      blockToSlotRequest(
        {
          starts_at: "09:00",
          ends_at: "09:30",
          block_type: "task",
          life_area: "work",
          task_ids: ["task-1"],
        },
        "2026-05-28",
      ),
    ).toEqual({
      block_type: "task",
      source: "ai",
      starts_at: "2026-05-28T09:00:00",
      ends_at: "2026-05-28T09:30:00",
      life_area: "work",
      task_ids: ["task-1"],
    });
  });

  it("defaults a missing life_area to personal", () => {
    expect(
      blockToSlotRequest(
        {
          starts_at: "11:30",
          ends_at: "12:00",
          block_type: "task",
          task_ids: [],
        },
        "2026-05-28",
      ),
    ).toMatchObject({ life_area: "personal" });
  });
});
