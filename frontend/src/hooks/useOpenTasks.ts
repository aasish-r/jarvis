import { useQuery } from "@tanstack/react-query";
import { listOpenTasks } from "../api/tasks";
import { queryKeys } from "../lib/queryKeys";
import type { TaskSummaryOut } from "../types/planner";
import type { TaskResponse } from "../types/tasks";

function toSummary(task: TaskResponse): TaskSummaryOut {
  return {
    id: task.id,
    title: task.title,
    priority: task.priority,
    effort_category: task.effort_category,
    goal_id: task.goal_id,
    life_area: task.life_area ?? "personal",
    due_date: task.due_date,
    estimated_minutes: task.estimated_minutes,
    completed_at: task.completed_at,
  };
}

export function useOpenTasks(): {
  tasks: TaskSummaryOut[];
  loading: boolean;
  error: Error | null;
} {
  const { data, isLoading, error } = useQuery({
    queryKey: queryKeys.tasks.openTasks(),
    queryFn: () => listOpenTasks(),
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  });

  return {
    tasks: data ? data.data.map(toSummary) : [],
    loading: isLoading,
    error: (error as Error | null) ?? null,
  };
}
