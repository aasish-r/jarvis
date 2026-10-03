import { useQuery } from "@tanstack/react-query";
import { getInsights } from "../api/tasks";
import { queryKeys } from "../lib/queryKeys";

export function useInsights(weekStart: string) {
  const { data: insights = [], isLoading: loading } = useQuery({
    queryKey: queryKeys.tasks.insights(weekStart),
    queryFn: () => getInsights(weekStart),
    staleTime: 5 * 60 * 1000,
  });

  return { insights, loading };
}
