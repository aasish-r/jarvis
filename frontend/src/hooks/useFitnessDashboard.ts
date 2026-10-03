import { useQuery } from "@tanstack/react-query";
import { getDashboard } from "../api/fitness";
import { queryKeys } from "../lib/queryKeys";

export function useFitnessDashboard(date: string) {
  return useQuery({
    queryKey: queryKeys.fitness.dashboard(date),
    queryFn: () => getDashboard(date),
    staleTime: 30_000,
  });
}
