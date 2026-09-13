import { useEffect, useRef } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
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

export type PlanActionId = "accept" | "reject";

/**
 * Routes a proposed-block decision through the Conversation's trust spine when
 * the `planner.dayPlan` Pane is rendered from a View Component; when it is
 * rendered outside the Conversation the hook falls back to the REST endpoints.
 */
export interface PlanActionInvoker {
  invoke: (
    actionId: PlanActionId,
    params: Record<string, unknown>,
  ) => Promise<unknown>;
}

/**
 * Hook managing the full AI plan lifecycle: generate, persist,
 * accept/reject individual blocks, approve-all/reject-all.
 *
 * Hydrates proposal from localStorage on mount; discards on date change.
 * When `actionInvoker` is supplied, accept/reject run through the trust spine
 * (Capabilities `planner.accept_block` / `planner.reject_block`) instead of the
 * REST slot-creation and feedback endpoints.
 */
export function useAiPlan(
  date: string,
  userId: string,
  actionInvoker?: PlanActionInvoker,
) {
  const queryClient = useQueryClient();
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
    mutationFn: (planningAnswer?: string) => generateAiPlan(date, planningAnswer),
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

    if (actionInvoker) {
      // Trust-spine path: the capability creates the slot and records feedback.
      try {
        await actionInvoker.invoke("accept", blockInvokeParams(block, index, date));
        await queryClient.invalidateQueries({ queryKey: ["dayPlan", date] });
      } catch {
        // Keep parity with the REST path: still mark accepted for feedback.
      }
      proposalStore.acceptBlock(index);
      return;
    }

    // Persist the real time_block first so the dayPlan query has it before we
    // unmount the proposed overlay; otherwise the grid briefly shows nothing.
    const slotData = blockToSlotRequest(block, date);
    try {
      await createSlot(slotData);
      await queryClient.invalidateQueries({ queryKey: ["dayPlan", date] });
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
    if (actionInvoker) {
      try {
        await actionInvoker.invoke("reject", {
          date,
          block_index: index,
          reason: reason ?? null,
        });
      } catch {
        // Keep parity with the REST path: still mark rejected for feedback.
      }
      proposalStore.rejectBlock(index);
      return;
    }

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

    if (actionInvoker) {
      await Promise.all(
        pending.map(({ block, index }) =>
          actionInvoker
            .invoke("accept", blockInvokeParams(block, index, date))
            .catch(() => null),
        ),
      );
      await queryClient.invalidateQueries({ queryKey: ["dayPlan", date] });
      proposalStore.approveAll();
      return;
    }

    // Create all slots and wait for the dayPlan query to refresh before
    // marking them accepted, so the overlays don't unmount before the real
    // GridBlocks land.
    const slotPromises = pending.map(({ block }) =>
      createSlot(blockToSlotRequest(block, date)).catch(() => null),
    );
    await Promise.all(slotPromises);
    await queryClient.invalidateQueries({ queryKey: ["dayPlan", date] });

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
    if (actionInvoker) {
      await Promise.all(
        pending.map(({ index }) =>
          actionInvoker
            .invoke("reject", { date, block_index: index, reason: null })
            .catch(() => null),
        ),
      );
      proposalStore.rejectAll();
      return;
    }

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
    generate: (planningAnswer?: string) => generate.mutate(planningAnswer),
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
 * Map a ProposedBlock to the params `planner.accept_block` validates.
 */
export function blockInvokeParams(
  block: ProposedBlock,
  index: number,
  date: string,
): Record<string, unknown> {
  return {
    date,
    block_index: index,
    block_type: block.block_type,
    starts_at: `${date}T${block.starts_at}:00`,
    ends_at: `${date}T${block.ends_at}:00`,
    life_area: block.life_area ?? "personal",
    effort_category: block.effort_category ?? null,
    task_ids: block.task_ids,
  };
}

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
