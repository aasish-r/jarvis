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

const NO_TASK_TITLES: Record<string, string> = {};

/** Failure copy the Planner shows when a suggested-block write does not land. */
export function acceptanceErrorMessage(
  failed: number,
  attempted: number,
): string {
  if (attempted <= 1) {
    return "Couldn't place that block — nothing was booked. Try again.";
  }
  return `Couldn't place ${failed} of ${attempted} blocks — ${failed === 1 ? "it is" : "they are"} still pending. Try again.`;
}

/**
 * The deterministic board handoff suggestion.
 *
 * A suggestion is a read: nothing is booked until the user accepts a block.
 * Accepting goes through the normal slot-create path, and the server declares
 * the `dayPlan` effect so the grid refreshes on its own.
 *
 * Acceptance is honest and single-flight: a block only becomes "accepted"
 * after `POST /planner/slots` resolves, a failed write keeps it pending and
 * surfaces an error, and the in-flight guards below stop a double click (or
 * the reduced-motion/immediate accept path racing the rail) from writing twice.
 * Accept/reject status is per block index and lives in this hook (no
 * cross-page persistence — a plain Planner load never shows ghost blocks).
 */
export function useSuggestedPlan(
  date: string,
  taskTitles: Record<string, string> = NO_TASK_TITLES,
) {
  const [plan, setPlan] = useState<SuggestedPlan | null>(null);
  const [blockStatuses, setBlockStatuses] = useState<SuggestedBlockStatuses>(
    {},
  );
  const [acceptingBlockIndices, setAcceptingBlockIndices] = useState<number[]>(
    [],
  );
  const [acceptError, setAcceptError] = useState<string | null>(null);

  // The guards need the current state synchronously: a second click can arrive
  // before React re-renders with the first write's pending status.
  const blockStatusesRef = useRef<SuggestedBlockStatuses>({});
  const inFlightRef = useRef<Set<number>>(new Set());
  const approvingAllRef = useRef(false);
  // Bumped whenever the suggestion is replaced/discarded so a write that lands
  // afterwards cannot mutate a suggestion it no longer belongs to.
  const planVersionRef = useRef(0);

  const publishStatuses = useCallback((statuses: SuggestedBlockStatuses) => {
    blockStatusesRef.current = statuses;
    setBlockStatuses(statuses);
  }, []);

  const publishInFlight = useCallback(() => {
    setAcceptingBlockIndices(
      Array.from(inFlightRef.current).sort((left, right) => left - right),
    );
  }, []);

  const clearAcceptError = useCallback(() => setAcceptError(null), []);

  const suggestion = useMutation({
    mutationFn: (taskIds?: string[]) => suggestPlan(date, taskIds),
    onSuccess: (data) => {
      const statuses: SuggestedBlockStatuses = {};
      data.blocks.forEach((_block, index) => {
        statuses[index] = "pending";
      });
      planVersionRef.current += 1;
      inFlightRef.current.clear();
      approvingAllRef.current = false;
      publishStatuses(statuses);
      publishInFlight();
      setAcceptError(null);
      setPlan(data);
    },
  });
  const { mutate: runSuggest, reset: resetSuggestion } = suggestion;

  // A suggestion belongs to one day; switching days discards it (the old plan's
  // ghost blocks must not float over another day's grid).
  const suggestedDateRef = useRef(date);
  useEffect(() => {
    if (suggestedDateRef.current === date) return;
    suggestedDateRef.current = date;
    planVersionRef.current += 1;
    inFlightRef.current.clear();
    approvingAllRef.current = false;
    publishStatuses({});
    publishInFlight();
    setAcceptError(null);
    setPlan(null);
    resetSuggestion();
  }, [date, resetSuggestion, publishStatuses, publishInFlight]);

  const suggest = useCallback(
    (taskIds?: string[]) => runSuggest(taskIds),
    [runSuggest],
  );

  const acceptBlock = useCallback(
    async (index: number): Promise<boolean> => {
      const activePlan = plan;
      const block = activePlan?.blocks[index];
      if (!activePlan || !block) return false;
      // Single-flight across the whole suggestion: the bulk write and a single
      // accept (from a click, Enter, or the reduced-motion path) cannot both
      // run, and the same block cannot be written twice.
      if (approvingAllRef.current || inFlightRef.current.size > 0) return false;
      if ((blockStatusesRef.current[index] ?? "pending") !== "pending") {
        return false;
      }

      const version = planVersionRef.current;
      inFlightRef.current.add(index);
      publishInFlight();
      setAcceptError(null);
      try {
        await createSlot(blockToSlotRequest(block, date, taskTitles));
        if (planVersionRef.current !== version) return false;
        publishStatuses({ ...blockStatusesRef.current, [index]: "accepted" });
        return true;
      } catch {
        if (planVersionRef.current === version) {
          setAcceptError(acceptanceErrorMessage(1, 1));
        }
        return false;
      } finally {
        inFlightRef.current.delete(index);
        publishInFlight();
      }
    },
    [plan, date, taskTitles, publishStatuses, publishInFlight],
  );

  const rejectBlock = useCallback(
    (index: number) => {
      // A block with a write in flight is owned by that write.
      if (inFlightRef.current.has(index)) return;
      if ((blockStatusesRef.current[index] ?? "pending") !== "pending") return;
      publishStatuses({ ...blockStatusesRef.current, [index]: "rejected" });
    },
    [publishStatuses],
  );

  const approveAll = useCallback(async () => {
    const activePlan = plan;
    if (!activePlan) return;
    if (approvingAllRef.current || inFlightRef.current.size > 0) return;
    const pending = pendingBlocks(activePlan, blockStatusesRef.current);
    if (pending.length === 0) return;

    const version = planVersionRef.current;
    approvingAllRef.current = true;
    for (const { index } of pending) inFlightRef.current.add(index);
    publishInFlight();
    setAcceptError(null);

    // Create every pending slot, keeping each result so only the blocks that
    // really landed are marked accepted. The server's dayPlan effect refreshes
    // the grid for the successful ones.
    const results = await Promise.all(
      pending.map(async ({ block, index }) => {
        try {
          await createSlot(blockToSlotRequest(block, date, taskTitles));
          return { index, placed: true };
        } catch {
          return { index, placed: false };
        }
      }),
    );

    try {
      if (planVersionRef.current !== version) return;
      const placedIndices = results
        .filter((result) => result.placed)
        .map((result) => result.index);
      if (placedIndices.length > 0) {
        const next = { ...blockStatusesRef.current };
        for (const index of placedIndices) next[index] = "accepted";
        publishStatuses(next);
      }
      const failedCount = results.length - placedIndices.length;
      if (failedCount > 0) {
        setAcceptError(acceptanceErrorMessage(failedCount, results.length));
      }
    } finally {
      approvingAllRef.current = false;
      for (const { index } of pending) inFlightRef.current.delete(index);
      publishInFlight();
    }
  }, [plan, date, taskTitles, publishStatuses, publishInFlight]);

  const rejectAll = useCallback(() => {
    const next = { ...blockStatusesRef.current };
    for (const key of Object.keys(next)) {
      const index = Number(key);
      if (next[index] === "pending" && !inFlightRef.current.has(index)) {
        next[index] = "rejected";
      }
    }
    publishStatuses(next);
  }, [publishStatuses]);

  /**
   * Re-time one suggestion in place (a ghost block dragged to another slot).
   * Pure client state: the suggested window changes so accepting writes the
   * moved time, and nothing is booked until the user accepts.
   */
  const moveSuggestedBlock = useCallback((index: number, startsAt: string) => {
    if (inFlightRef.current.has(index)) return;
    if ((blockStatusesRef.current[index] ?? "pending") !== "pending") return;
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
    /** Indices whose slot write is in flight right now. */
    acceptingBlockIndices,
    /** True while any suggested-block write is in flight (single-flight). */
    isWriteInFlight: acceptingBlockIndices.length > 0,
    /** Failure from the last accept/approve-all, for the Planner to show. */
    acceptError,
    clearAcceptError,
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
  taskTitles: Record<string, string> = NO_TASK_TITLES,
): SlotCreateRequest {
  const title = acceptedBlockTitle(block, taskTitles);
  return {
    // Without an explicit title the server names the block after the task's
    // goal (or its effort category), so an accepted ghost block would rename
    // itself on accept. Send the name the user actually saw.
    ...(title ? { title } : {}),
    block_type: block.block_type,
    source: "ai",
    starts_at: `${date}T${block.starts_at}:00`,
    ends_at: `${date}T${block.ends_at}:00`,
    life_area: block.life_area ?? "personal",
    task_ids: block.task_ids,
  };
}

/**
 * The task title the ghost block displayed, so the accepted block keeps that
 * name. Multi-task suggestions lead with the first task, matching the ghost's
 * "first +N more" label. Returns undefined when no title is known, letting the
 * server's derivation stand.
 */
export function acceptedBlockTitle(
  block: SuggestedBlock,
  taskTitles: Record<string, string>,
): string | undefined {
  for (const taskId of block.task_ids) {
    const title = taskTitles[taskId];
    if (title) return title;
  }
  return undefined;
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

export interface SuggestedPlanProgress {
  /** Blocks the user has decided on (accepted or rejected). */
  resolvedCount: number;
  /** Whether any block still waits on the user. */
  hasPendingBlocks: boolean;
}

/**
 * The bulk-approve bar's summary. A missing status entry means a block that
 * arrived with the plan but was not seeded yet, so it still counts as pending.
 */
export function suggestedPlanProgress(
  plan: SuggestedPlan | null,
  blockStatuses: SuggestedBlockStatuses,
): SuggestedPlanProgress {
  if (!plan) return { resolvedCount: 0, hasPendingBlocks: false };
  const statuses = plan.blocks.map(
    (_block, index) => blockStatuses[index] ?? "pending",
  );
  return {
    resolvedCount: statuses.filter((status) => status !== "pending").length,
    hasPendingBlocks: statuses.some((status) => status === "pending"),
  };
}
