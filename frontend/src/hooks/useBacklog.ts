import { useQuery } from "@tanstack/react-query";
import { listBacklog } from "../api/tasks";

export function useBacklog() {
  const { data, isLoading: loading, refetch } = useQuery({
    queryKey: ["backlog"],
    queryFn: () => listBacklog(),
  });

  return {
    tasks: data?.data ?? [],
    total: data?.total ?? null,
    loading,
    refresh: refetch,
  };
}
