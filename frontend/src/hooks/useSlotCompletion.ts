import { useCallback, useContext, useState } from "react";
import { ToastContext } from "../ui/useToast";
import { useViewActions } from "../viewComponents";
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
  finishFocus: (
    id: string,
    options: { onSuccess: (block: TimeBlockOut) => void },
  ) => void;
  refetch: () => void;
}

/**
 * Owns the "a slot is done" behaviour. Marking a block complete routes through
 * the View Component action when a trust spine is present (a confirmation
 * outcome included) and falls back to the direct slot mutation otherwise. The
 * momentum toast is the completion's witness in both paths.
 *
 * Ticking a planned focus block also opens the optional focus check-in form
 * (`SessionFeedbackForm`), which the user can skip — the block is already done.
 * Finishing a running focus session opens the finished-slot editor and then the
 * same check-in, so both paths live here.
 */
export function useSlotCompletion({
  completeSlotAsync,
  updateSlotAsync,
  finishFocus,
  refetch,
}: UseSlotCompletionArgs) {
  const viewActions = useViewActions();
  const showToast = useContext(ToastContext);
  const [finishedBlockId, setFinishedBlockId] = useState<string | null>(null);
  const [focusCheckinBlockId, setFocusCheckinBlockId] = useState<string | null>(
    null,
  );

  const showFocusCheckinIfFocus = useCallback(
    (slot: TimeBlockOut | null | undefined) => {
      if (slot?.block_type === "focus") setFocusCheckinBlockId(slot.id);
    },
    [],
  );

  const handleCompleteBlock = useCallback(
    async (blockId: string) => {
      try {
        if (viewActions) {
          const result = await viewActions.invokeAction(
            "planner.dayCalendar",
            "complete",
            { block_id: blockId },
          );
          if (result.status === "pending") {
            showToast?.({ message: "Confirm this in the panel to finish." });
            return;
          }
          const output = (result.output ?? {}) as Partial<CompletionOut>;
          // The action seam already awaited the `dayPlan:<date>` effect.
          const summary =
            typeof output.summary === "string"
              ? output.summary
              : "Done — that counts.";
          const milestone =
            typeof output.milestone === "string" ? output.milestone : null;
          showToast?.({
            message: milestone ? `${summary} ${milestone}` : summary,
          });
          showFocusCheckinIfFocus(output.slot);
          return;
        }

        if (!completeSlotAsync) return;
        // `completeSlot` resolves after the declared day-plan effect settles.
        const completion = await completeSlotAsync(blockId);
        showToast?.({
          message: completion.milestone
            ? `${completion.summary} ${completion.milestone}`
            : completion.summary,
        });
        showFocusCheckinIfFocus(completion.slot);
      } catch {
        showToast?.({
          message: "Couldn't mark that done. Try again.",
          tone: "danger",
        });
      }
    },
    [viewActions, showToast, completeSlotAsync, showFocusCheckinIfFocus],
  );

  const handleFinishFocus = useCallback(
    (id: string) => {
      finishFocus(id, {
        onSuccess: (block) => {
          setFinishedBlockId(block.id);
          refetch();
        },
      });
    },
    [finishFocus, refetch],
  );

  const handleFinishedSlotUpdate = useCallback(
    async (id: string, data: SlotUpdateRequest) => {
      await updateSlotAsync({ id, data });
      setFinishedBlockId(null);
      setFocusCheckinBlockId(id);
    },
    [updateSlotAsync],
  );

  return {
    handleCompleteBlock,
    handleFinishFocus,
    handleFinishedSlotUpdate,
    finishedBlockId,
    focusCheckinBlockId,
    beginFocusCheckin: (blockId: string) => setFocusCheckinBlockId(blockId),
    clearFinishedBlock: () => setFinishedBlockId(null),
    clearFocusCheckin: () => setFocusCheckinBlockId(null),
  };
}
