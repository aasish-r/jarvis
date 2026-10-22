import { useMutation, useQueryClient } from "@tanstack/react-query";
import { finishFocusSession, startFocusSession } from "../api/planner";
import { queryKeys } from "../lib/queryKeys";
import type { DayPlan, TimeBlockOut } from "../types/planner";

export function useFocusSession(date: string) {
  const queryClient = useQueryClient();
  const queryKey = queryKeys.dayPlan(date);

  const refresh = (block: TimeBlockOut) => {
    // The server declares a dayPlan effect on the response; this merge just
    // makes the running session visible before the refetch lands.
    queryClient.setQueryData<DayPlan>(queryKey, (old) => {
      if (!old) return old;
      const hasBlock = old.scheduled_blocks.some(({ id }) => id === block.id);
      return {
        ...old,
        scheduled_blocks: hasBlock
          ? old.scheduled_blocks.map((item) =>
              item.id === block.id ? block : item,
            )
          : [...old.scheduled_blocks, block],
      };
    });
  };

  const start = useMutation({
    mutationFn: startFocusSession,
    onSuccess: refresh,
  });
  const finish = useMutation({
    mutationFn: finishFocusSession,
    onSuccess: refresh,
  });

  return {
    startFocus: start.mutate,
    finishFocus: finish.mutate,
    isStarting: start.isPending,
    isFinishing: finish.isPending,
    startError: start.isError,
    finishError: finish.isError,
  };
}
