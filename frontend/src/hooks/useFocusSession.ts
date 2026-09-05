import { useMutation, useQueryClient } from "@tanstack/react-query";
import { finishFocusSession, startFocusSession } from "../api/planner";
import type { DayPlan, PlannerTimeBlock } from "../types/api";

export function useFocusSession(date: string) {
  const queryClient = useQueryClient();
  const queryKey = ["dayPlan", date];

  const refresh = (block: PlannerTimeBlock) => {
    queryClient.setQueryData<DayPlan>(queryKey, (old) => {
      if (!old) return old;
      const hasBlock = old.scheduled_blocks.some(({ id }) => id === block.id);
      return {
        ...old,
        scheduled_blocks: hasBlock
          ? old.scheduled_blocks.map((item) => (item.id === block.id ? block : item))
          : [...old.scheduled_blocks, block],
      };
    });
    queryClient.invalidateQueries({ queryKey });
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
