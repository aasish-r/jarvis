import { useQuery } from "@tanstack/react-query";
import { getHealthTimeline } from "../api/health";
import type { HealthIssueStatus } from "../types/health";

export function useHealthTimeline(filters: { date_from?: string; date_to?: string; status?: HealthIssueStatus }, profileUserId?: string) {
  const query = useQuery({
    queryKey: ["health", "timeline", profileUserId, filters],
    queryFn: () => getHealthTimeline(filters, profileUserId),
  });
  return { items: query.data ?? [], loading: query.isLoading, isError: query.isError, refetch: query.refetch };
}
