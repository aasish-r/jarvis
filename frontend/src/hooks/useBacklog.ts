import { useQuery } from "@tanstack/react-query";
import { listBacklog } from "../api/tasks";
import { queryKeys } from "../lib/queryKeys";

export function useBacklog() {
  const {
    data,
    isLoading: loading,
    refetch,
  } = useQuery({
    queryKey: queryKeys.tasks.backlog(),
    queryFn: () => listBacklog(),
  });

  return {
    tasks: data?.data ?? [],
    total: data?.total ?? null,
    loading,
    refresh: refetch,
  };
}
