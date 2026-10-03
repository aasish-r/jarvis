import { useQuery } from "@tanstack/react-query";
import { getMilestones } from "../api/fitness";
import { queryKeys } from "../lib/queryKeys";

export function useMilestones(limit = 20) {
  return useQuery({
    queryKey: queryKeys.fitness.milestones(limit),
    queryFn: () => getMilestones(limit),
    staleTime: 60_000,
  });
}
