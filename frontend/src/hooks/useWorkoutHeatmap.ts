import { useQuery } from "@tanstack/react-query";
import { getHeatmap } from "../api/fitness";
import { queryKeys } from "../lib/queryKeys";

export function useWorkoutHeatmap(weeks = 12) {
  return useQuery({
    queryKey: queryKeys.fitness.heatmap(weeks),
    queryFn: () => getHeatmap(weeks),
    staleTime: 60_000,
  });
}
