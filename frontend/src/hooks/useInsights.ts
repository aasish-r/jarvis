import { useQuery } from "@tanstack/react-query";
import { getInsights } from "../api/tasks";

export function useInsights(weekStart: string) {
  const { data: insights = [], isLoading: loading } = useQuery({
    queryKey: ["insights", weekStart],
    queryFn: () => getInsights(weekStart),
    staleTime: 5 * 60 * 1000,
  });

  return { insights, loading };
}
