import { useQuery } from "@tanstack/react-query";
import { listOpenTasks } from "../api/tasks";
import type { PlannerTaskSummary, Task } from "../types/api";

function toSummary(task: Task): PlannerTaskSummary {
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
  tasks: PlannerTaskSummary[];
  loading: boolean;
  error: Error | null;
} {
  const { data, isLoading, error } = useQuery<Task[]>({
    queryKey: ["openTasks"],
    queryFn: listOpenTasks,
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  });

  return {
    tasks: data ? data.map(toSummary) : [],
    loading: isLoading,
    error: (error as Error | null) ?? null,
  };
}
