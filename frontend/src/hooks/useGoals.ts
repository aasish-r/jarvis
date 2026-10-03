import { useQuery } from "@tanstack/react-query";
import { listGoals } from "../api/goals";
import { queryKeys } from "../lib/queryKeys";

export function useGoals() {
  return useQuery({
    queryKey: queryKeys.goals(),
    queryFn: listGoals,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
  });
}
