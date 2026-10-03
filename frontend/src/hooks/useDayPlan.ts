import { useQuery } from "@tanstack/react-query";
import { fetchDayPlan } from "../api/planner";
import { queryKeys } from "../lib/queryKeys";
import type { DayPlan } from "../types/planner";

export function useDayPlan(date: string) {
  const {
    data: dayPlan,
    isLoading: loading,
    error,
    refetch,
  } = useQuery<DayPlan>({
    queryKey: queryKeys.dayPlan(date),
    queryFn: () => fetchDayPlan(date),
    staleTime: 30_000,
    refetchOnWindowFocus: true,
  });

  return { dayPlan, loading, error, refetch };
}
