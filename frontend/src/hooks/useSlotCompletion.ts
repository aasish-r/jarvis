import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useContext, useState } from "react";
import { ToastContext } from "../ui/useToast";
import { useViewActions } from "../viewComponents";
import type {
  CompletionOut,
  SlotUpdateRequest,
  TimeBlockOut,
} from "../types/planner";

interface UseSlotCompletionArgs {
  selectedDate: string;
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
 * the View Component action when a trust spine is present (confirmation or
 * blocked outcomes included) and falls back to the direct slot mutation
 * otherwise. Finishing a focus session opens the same finished-slot editor and
 * optional check-in, so both paths live here.
 */
export function useSlotCompletion({
  selectedDate,
  completeSlotAsync,
  updateSlotAsync,
  finishFocus,
  refetch,
}: UseSlotCompletionArgs) {
  const queryClient = useQueryClient();
  const viewActions = useViewActions();
  const showToast = useContext(ToastContext);
  const [finishedBlockId, setFinishedBlockId] = useState<string | null>(null);
  const [focusCheckinBlockId, setFocusCheckinBlockId] = useState<string | null>(
    null,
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
          if (result.status === "blocked") {
            showToast?.({
              message: result.message || "That slot can't be completed.",
              tone: "danger",
            });
            return;
          }
          const output = (result.output ?? {}) as Partial<CompletionOut>;
          await queryClient.invalidateQueries({
            queryKey: ["dayPlan", selectedDate],
          });
          const summary =
            typeof output.summary === "string"
              ? output.summary
              : "Done — that counts.";
          const milestone =
            typeof output.milestone === "string" ? output.milestone : null;
          showToast?.({
            message: milestone ? `${summary} ${milestone}` : summary,
          });
          return;
        }

        if (!completeSlotAsync) return;
        const completion = await completeSlotAsync(blockId);
        await queryClient.invalidateQueries({
          queryKey: ["dayPlan", selectedDate],
        });
        showToast?.({
          message: completion.milestone
            ? `${completion.summary} ${completion.milestone}`
            : completion.summary,
        });
      } catch {
        showToast?.({
          message: "Couldn't mark that done. Try again.",
          tone: "danger",
        });
      }
    },
    [viewActions, showToast, queryClient, selectedDate, completeSlotAsync],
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
    clearFinishedBlock: () => setFinishedBlockId(null),
    clearFocusCheckin: () => setFocusCheckinBlockId(null),
  };
}
