import { useCallback, useContext } from "react";
import { ToastContext } from "../ui/useToast";
import { getViewComponent } from "../viewComponents/registry";
import { useViewActions } from "../viewComponents/ViewActionsContext";
import { SlotFollowUpContext, useSlotFollowUpState } from "./useSlotFollowUp";
import {
  completionMessage,
  useViewActionInvoker,
} from "./useViewActionInvoker";
import type {
  CompletionOut,
  SlotUpdateRequest,
  TimeBlockOut,
} from "../types/planner";

interface UseSlotCompletionArgs {
  completeSlotAsync?: (id: string) => Promise<CompletionOut>;
  updateSlotAsync: (args: {
    id: string;
    data: SlotUpdateRequest;
  }) => Promise<unknown>;
}

/**
 * Owns the "a slot is done" behaviour. Marking a block complete routes through
 * the View Component action when a trust spine is present (a confirmation
 * outcome included) and falls back to the direct slot mutation otherwise. The
 * momentum toast is the completion's witness in both paths.
 *
 * Ticking a planned focus block also opens the optional focus check-in form
 * (`SessionFeedbackForm`), which the user can skip — the block is already done.
 * Finishing a running focus session (the top bar's running-focus chip) opens
 * the finished-slot editor and then the same check-in; their state is shared
 * through `SlotFollowUpContext`, so the Planner shows them whichever route the
 * session was finished from.
 */
export function useSlotCompletion({
  completeSlotAsync,
  updateSlotAsync,
}: UseSlotCompletionArgs) {
  const viewActions = useViewActions();
  // The Planner is not a hosted View Component, so it has no injected action
  // allowlist; read the one registered `planner.dayCalendar` entry instead of
  // restating its capability. Registration happens when the registry module is
  // imported (App imports it), so this resolves by the first render.
  const plannerActions = getViewComponent("planner.dayCalendar")?.actions;
  const invoker = useViewActionInvoker("planner.dayCalendar", plannerActions);
  const showToast = useContext(ToastContext);
  const sharedFollowUp = useContext(SlotFollowUpContext);
  const localFollowUp = useSlotFollowUpState();
  const {
    finishedBlockId,
    setFinishedBlockId,
    focusCheckinBlockId,
    setFocusCheckinBlockId,
  } = sharedFollowUp ?? localFollowUp;

  const showFocusCheckinIfFocus = useCallback(
    (slot: TimeBlockOut | null | undefined) => {
      if (slot?.block_type === "focus") setFocusCheckinBlockId(slot.id);
    },
    [setFocusCheckinBlockId],
  );

  const handleCompleteBlock = useCallback(
    async (blockId: string) => {
      if (viewActions && plannerActions?.complete) {
        // The action seam owns the pending/success/failure copy and awaits the
        // completion's declared `dayPlan:<date>` effect before resolving.
        await invoker.run({
          actionId: "complete",
          itemId: blockId,
          params: { block_id: blockId },
          pendingMessage: "Confirm this in the conversation to finish.",
          successMessage: (result) => completionMessage(result.output),
          failureMessage: "Couldn't mark that done. Try again.",
          onSuccess: (result) => {
            const output = (result.output ?? {}) as Partial<CompletionOut>;
            showFocusCheckinIfFocus(output.slot);
          },
        });
        return;
      }

      if (!completeSlotAsync) return;
      try {
        // `completeSlot` resolves after the declared day-plan effect settles.
        const completion = await completeSlotAsync(blockId);
        showToast?.({ message: completionMessage(completion) });
        showFocusCheckinIfFocus(completion.slot);
      } catch {
        showToast?.({
          message: "Couldn't mark that done. Try again.",
          tone: "danger",
        });
      }
    },
    [
      viewActions,
      plannerActions,
      invoker,
      showToast,
      completeSlotAsync,
      showFocusCheckinIfFocus,
    ],
  );

  const handleFinishedSlotUpdate = useCallback(
    async (id: string, data: SlotUpdateRequest) => {
      await updateSlotAsync({ id, data });
      setFinishedBlockId(null);
      setFocusCheckinBlockId(id);
    },
    [updateSlotAsync, setFinishedBlockId, setFocusCheckinBlockId],
  );

  return {
    handleCompleteBlock,
    handleFinishedSlotUpdate,
    finishedBlockId,
    focusCheckinBlockId,
    beginFocusCheckin: (blockId: string) => setFocusCheckinBlockId(blockId),
    clearFinishedBlock: () => setFinishedBlockId(null),
    clearFocusCheckin: () => setFocusCheckinBlockId(null),
  };
}
