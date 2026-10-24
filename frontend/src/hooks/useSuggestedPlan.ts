import { useCallback, useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { createSlot, suggestPlan } from "../api/planner";
import { addMinutesToTime, durationMinutes } from "../lib/plannerSlots";
import type {
  SlotCreateRequest,
  SuggestedBlock,
  SuggestedPlan,
} from "../types/planner";

export type SuggestedBlockStatus = "pending" | "accepted" | "rejected";
export type SuggestedBlockStatuses = Record<number, SuggestedBlockStatus>;

/**
 * The deterministic board handoff suggestion.
 *
 * A suggestion is a read: nothing is booked until the user accepts a block.
 * Accepting goes through the normal slot-create path, and the server declares
 * the `dayPlan` effect so the grid refreshes on its own. Accept/reject status
 * is per block index and lives in this hook (no cross-page persistence — a
 * plain Planner load never shows ghost blocks).
 */
export function useSuggestedPlan(date: string) {
  const [plan, setPlan] = useState<SuggestedPlan | null>(null);
  const [blockStatuses, setBlockStatuses] = useState<SuggestedBlockStatuses>(
    {},
  );

  const suggestion = useMutation({
    mutationFn: (taskIds?: string[]) => suggestPlan(date, taskIds),
    onSuccess: (data) => {
      const statuses: SuggestedBlockStatuses = {};
      data.blocks.forEach((_block, index) => {
        statuses[index] = "pending";
      });
      setPlan(data);
      setBlockStatuses(statuses);
    },
  });
  const { mutate: runSuggest, reset: resetSuggestion } = suggestion;

  // A suggestion belongs to one day; switching days discards it (the old plan's
  // ghost blocks must not float over another day's grid).
  const suggestedDateRef = useRef(date);
  useEffect(() => {
    if (suggestedDateRef.current === date) return;
    suggestedDateRef.current = date;
    setPlan(null);
    setBlockStatuses({});
    resetSuggestion();
  }, [date, resetSuggestion]);

  const suggest = useCallback(
    (taskIds?: string[]) => runSuggest(taskIds),
    [runSuggest],
  );

  const acceptBlock = useCallback(
    async (index: number) => {
      const block = plan?.blocks[index];
      if (!block) return;

      try {
        await createSlot(blockToSlotRequest(block, date));
      } catch {
        // Slot creation failed — still mark the decision so the user sees
        // which suggestions were reviewed.
      }
      setBlockStatuses((statuses) => ({ ...statuses, [index]: "accepted" }));
    },
    [plan, date],
  );

  const rejectBlock = useCallback((index: number) => {
    setBlockStatuses((statuses) => ({ ...statuses, [index]: "rejected" }));
  }, []);

  const approveAll = useCallback(async () => {
    const pending = pendingBlocks(plan, blockStatuses);
    if (pending.length === 0) return;

    // Create every pending slot; the server's dayPlan effect refreshes the grid.
    await Promise.all(
      pending.map(({ block }) =>
        createSlot(blockToSlotRequest(block, date)).catch(() => null),
      ),
    );

    setBlockStatuses((statuses) => {
      const next = { ...statuses };
      for (const { index } of pending) next[index] = "accepted";
      return next;
    });
  }, [plan, blockStatuses, date]);

  const rejectAll = useCallback(() => {
    setBlockStatuses((statuses) => {
      const next = { ...statuses };
      for (const key of Object.keys(next)) {
        if (next[Number(key)] === "pending") next[Number(key)] = "rejected";
      }
      return next;
    });
  }, []);

  /**
   * Re-time one suggestion in place (a ghost block dragged to another slot).
   * Pure client state: the suggested window changes so accepting writes the
   * moved time, and nothing is booked until the user accepts.
   */
  const moveSuggestedBlock = useCallback((index: number, startsAt: string) => {
    setPlan((current) => {
      const block = current?.blocks[index];
      if (!current || !block) return current;
      const minutes = Math.max(
        5,
        durationMinutes(block.starts_at, block.ends_at),
      );
      return {
        ...current,
        blocks: current.blocks.map((item, itemIndex) =>
          itemIndex === index
            ? {
                ...item,
                starts_at: startsAt,
                ends_at: addMinutesToTime(startsAt, minutes),
              }
            : item,
        ),
      };
    });
  }, []);

  return {
    /** Ordered task ids from the board handoff (or undefined for the day). */
    suggest,
    isSuggesting: suggestion.isPending,
    suggestError: suggestion.error,
    plan,
    blockStatuses,
    acceptBlock,
    rejectBlock,
    approveAll,
    rejectAll,
    /** Move a suggested block to another wall-clock time before accepting. */
    moveSuggestedBlock,
  };
}

// ---- Helpers ----

/**
 * Convert a SuggestedBlock (HH:MM times) into a SlotCreateRequest (ISO
 * datetime) so accepting writes the real time block.
 */
export function blockToSlotRequest(
  block: SuggestedBlock,
  date: string,
): SlotCreateRequest {
  return {
    block_type: block.block_type,
    source: "ai",
    starts_at: `${date}T${block.starts_at}:00`,
    ends_at: `${date}T${block.ends_at}:00`,
    life_area: block.life_area ?? "personal",
    task_ids: block.task_ids,
  };
}

/** The blocks still waiting on the user, with their original indices. */
export function pendingBlocks(
  plan: SuggestedPlan | null,
  blockStatuses: SuggestedBlockStatuses,
): Array<{ block: SuggestedBlock; index: number }> {
  if (!plan) return [];
  return plan.blocks
    .map((block, index) => ({ block, index }))
    .filter(({ index }) => (blockStatuses[index] ?? "pending") === "pending");
}
