import { useQuery } from "@tanstack/react-query";
import { getFitnessDays } from "../api/fitness";
import { queryKeys } from "../lib/queryKeys";

export function useFitnessDays(from: string, to: string) {
  return useQuery({
    queryKey: queryKeys.fitness.days(from, to),
    queryFn: () => getFitnessDays(from, to),
    staleTime: 30_000,
  });
}
