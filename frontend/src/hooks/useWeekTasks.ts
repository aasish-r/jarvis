import { useQuery } from "@tanstack/react-query";
import { listWeekTasks } from "../api/tasks";

export function useWeekTasks(weekStart: string) {
  const {
    data: tasks = [],
    isLoading: loading,
    refetch,
  } = useQuery({
    queryKey: ["weekTasks", weekStart],
    queryFn: () => listWeekTasks(weekStart),
  });

  return { tasks, loading, refresh: refetch };
}
