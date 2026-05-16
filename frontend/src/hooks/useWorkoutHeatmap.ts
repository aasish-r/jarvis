import { useQuery } from "@tanstack/react-query";
import { getHeatmap } from "../api/fitness";

export function useWorkoutHeatmap(weeks = 12) {
  return useQuery({
    queryKey: ["fitness", "heatmap", weeks],
    queryFn: () => getHeatmap(weeks),
    staleTime: 60_000,
  });
}
