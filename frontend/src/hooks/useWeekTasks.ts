import { useQuery } from "@tanstack/react-query";
import { listWeekTasks } from "../api/tasks";
import { queryKeys } from "../lib/queryKeys";
import type { TaskFilter } from "../types/tasks";

export function useWeekTasks(weekStart: string, filter: TaskFilter = {}) {
  const active = Object.keys(filter).length > 0 ? filter : undefined;
  const {
    data,
    isLoading: loading,
    refetch,
  } = useQuery({
    queryKey: queryKeys.tasks.weekTasks(weekStart, active),
    queryFn: () => listWeekTasks(weekStart, active),
  });

  return {
    tasks: data?.data ?? [],
    total: data?.total ?? null,
    loading,
    refresh: refetch,
  };
}
