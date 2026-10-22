import { useQuery } from "@tanstack/react-query";
import type { HealthIssueStatus } from "../types/health";
import { queryKeys } from "../lib/queryKeys";
import { useHealthApi } from "./useHealthApi";

export function useHealthTimeline(filters: {
  date_from?: string;
  date_to?: string;
  status?: HealthIssueStatus;
}) {
  const api = useHealthApi();
  const query = useQuery({
    queryKey: queryKeys.health.timeline(api.profileUserId, filters),
    queryFn: () => api.getHealthTimeline(filters),
  });
  return {
    items: query.data ?? [],
    loading: query.isLoading,
    isError: query.isError,
    refetch: query.refetch,
  };
}
