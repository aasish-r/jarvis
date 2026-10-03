import { useQuery } from "@tanstack/react-query";
import { fetchMomentum } from "../api/planner";
import { queryKeys } from "../lib/queryKeys";
import type { MomentumOut } from "../types/planner";

export function useMomentum(date: string, enabled = true) {
  const { data, isLoading, isError } = useQuery<MomentumOut>({
    queryKey: queryKeys.momentum(date),
    queryFn: () => fetchMomentum(date),
    staleTime: 30_000,
    enabled,
  });

  return { momentum: data, isLoading, isError };
}
