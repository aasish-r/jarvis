import { useCallback, useEffect, useState } from "react";
import { listWeekTasks } from "../api/tasks";
import type { Task } from "../types/api";

export function useWeekTasks(weekStart: string) {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const data = await listWeekTasks(weekStart);
      setTasks(data);
    } finally {
      setLoading(false);
    }
  }, [weekStart]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return { tasks, loading, refresh };
}
