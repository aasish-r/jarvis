import { useQuery } from "@tanstack/react-query";
import { listGoals } from "../api/goals";

export function useGoals() {
  return useQuery({
    queryKey: ["goals"],
    queryFn: listGoals,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
  });
}
