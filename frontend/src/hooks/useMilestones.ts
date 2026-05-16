import { useQuery } from "@tanstack/react-query";
import { getMilestones } from "../api/fitness";

export function useMilestones(limit = 20) {
  return useQuery({
    queryKey: ["fitness", "milestones", limit],
    queryFn: () => getMilestones(limit),
    staleTime: 60_000,
  });
}
