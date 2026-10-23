import { useEffect, useRef } from "react";
import { useMutation } from "@tanstack/react-query";
import {
  createSlot,
  generateAiPlan,
  submitAiPlanFeedback,
} from "../api/planner";
import type { ProposedBlock, SlotCreateRequest } from "../types/planner";
import {
  proposalStore,
  useProposalStore,
  getPendingBlocks,
} from "../stores/proposalStore";

/**
 * Hook managing the full AI plan lifecycle: generate, persist,
 * accept/reject individual blocks, approve-all/reject-all.
 *
 * Hydrates proposal from localStorage on mount; discards on date change.
 */
export function useAiPlan(date: string, userId: string) {
  const proposalState = useProposalStore();
  const prevDateRef = useRef(date);

  // Hydrate from localStorage on mount or when date/userId change
  useEffect(() => {
    if (prevDateRef.current !== date) {
      // Date changed — clear old proposal before hydrating new date
      proposalStore.clear();
      prevDateRef.current = date;
    }
    proposalStore.hydrate(userId, date);
  }, [date, userId]);

  // --- Generate mutation ---
  const generate = useMutation({
    mutationFn: ({
      planningAnswer,
      taskIds,
    }: {
      planningAnswer?: string;
      taskIds?: string[];
    }) => generateAiPlan(date, planningAnswer, taskIds),
    onSuccess: (data) => {
      // Discard previous proposal on re-run (D-14)
      proposalStore.setKey(userId, date);
      if (!data.error && data.proposal) {
        proposalStore.setProposal(data.proposal);
      }
    },
  });

  // --- Accept a single block ---
  async function acceptBlock(index: number) {
    const block = proposalState.proposal?.blocks[index];
    if (!block) return;

    // Persist the real time_block. The server declares a dayPlan effect, so the
    // day-plan query refreshes on its own.
    const slotData = blockToSlotRequest(block, date);
    try {
      await createSlot(slotData);
    } catch {
      // Slot creation failed — still mark accepted so the user sees feedback
    }

    proposalStore.acceptBlock(index);

    // Log feedback (fire-and-forget)
    submitAiPlanFeedback({
      action: "accept",
      block_index: index,
      date,
    }).catch(() => {});
  }

  // --- Reject a single block ---
  async function rejectBlock(index: number, reason?: string) {
    proposalStore.rejectBlock(index);

    // Log feedback (fire-and-forget)
    submitAiPlanFeedback({
      action: "reject",
      block_index: index,
      reason,
      date,
    }).catch(() => {});
  }

  // --- Approve all pending blocks ---
  async function approveAll() {
    const pending = getPendingBlocks(proposalState);
    if (pending.length === 0) return;

    // Create every pending slot; the server's dayPlan effect refreshes the grid.
    const slotPromises = pending.map(({ block }) =>
      createSlot(blockToSlotRequest(block, date)).catch(() => null),
    );
    await Promise.all(slotPromises);

    proposalStore.approveAll();

    // Log feedback for each (fire-and-forget)
    for (const { index } of pending) {
      submitAiPlanFeedback({
        action: "accept",
        block_index: index,
        date,
      }).catch(() => {});
    }
  }

  // --- Reject all pending blocks ---
  async function rejectAll() {
    const pending = getPendingBlocks(proposalState);
    proposalStore.rejectAll();

    // Log feedback for each (fire-and-forget)
    for (const { index } of pending) {
      submitAiPlanFeedback({
        action: "reject",
        block_index: index,
        date,
      }).catch(() => {});
    }
  }

  return {
    // `taskIds` is the board handoff's ordered TODAY selection (round 2).
    generate: (planningAnswer?: string, taskIds?: string[]) =>
      generate.mutate({ planningAnswer, taskIds }),
    isGenerating: generate.isPending,
    generateError: generate.error,
    generateResult: generate.data,
    proposal: proposalState.proposal,
    blockStatuses: proposalState.blockStatuses,
    generatedAt: proposalState.generatedAt,
    acceptBlock,
    rejectBlock,
    approveAll,
    rejectAll,
  };
}

// ---- Helpers ----

/**
 * Convert a ProposedBlock (HH:MM times) into a SlotCreateRequest (ISO datetime).
 */
export function blockToSlotRequest(
  block: ProposedBlock,
  date: string,
): SlotCreateRequest {
  return {
    block_type: block.block_type as SlotCreateRequest["block_type"],
    source: "ai",
    starts_at: `${date}T${block.starts_at}:00`,
    ends_at: `${date}T${block.ends_at}:00`,
    life_area: block.life_area ?? "personal",
    effort_category:
      (block.effort_category as SlotCreateRequest["effort_category"]) ?? null,
    task_ids: block.task_ids,
  };
}
