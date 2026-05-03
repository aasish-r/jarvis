import { useQuery } from "@tanstack/react-query";
import { listBacklog } from "../api/tasks";

export function useBacklog() {
  const {
    data: tasks = [],
    isLoading: loading,
    refetch,
  } = useQuery({
    queryKey: ["backlog"],
    queryFn: listBacklog,
  });

  return { tasks, loading, refresh: refetch };
}
