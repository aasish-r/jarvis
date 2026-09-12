import { useMutation, useQueryClient } from "@tanstack/react-query";
import { approveSuggestion } from "../api/suggestions";
import type { FitnessDashboard } from "../types/fitness";

interface Args {
  suggestionId: string;
  optimisticKcalDelta?: number;
}

export function useApproveSuggestion(date: string) {
  const qc = useQueryClient();
  const key = ["fitness", "dashboard", date] as const;
  return useMutation({
    mutationFn: ({ suggestionId }: Args) => approveSuggestion(suggestionId),
    onMutate: async ({ optimisticKcalDelta }: Args) => {
      await qc.cancelQueries({ queryKey: key });
      const prev = qc.getQueryData<FitnessDashboard>(key);
      if (prev && optimisticKcalDelta) {
        qc.setQueryData<FitnessDashboard>(key, {
          ...prev,
          kcal: {
            ...prev.kcal,
            consumed: prev.kcal.consumed + optimisticKcalDelta,
          },
        });
      }
      return { prev };
    },
    onError: (_err, _vars, ctx) => {
      if (ctx?.prev) qc.setQueryData(key, ctx.prev);
    },
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["fitness"] });
      qc.invalidateQueries({ queryKey: ["suggestions"] });
      qc.invalidateQueries({ queryKey: ["suggestionsCount"] });
    },
  });
}
