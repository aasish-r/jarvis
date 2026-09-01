import { useCallback, useMemo } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { getHealthIssue, listHealthIssues } from "../api/health";
import type { HealthDomain, HealthIssueListStatus } from "../types/health";

export function useHealthIssues(domain: HealthDomain, filters: { date_from?: string; date_to?: string; category?: string; status?: HealthIssueListStatus } = {}, enabled = true, profileUserId?: string) {
  const queryClient = useQueryClient();
  const key = useMemo(() => ["health", "issues", domain, filters, profileUserId] as const, [domain, filters, profileUserId]);
  const query = useQuery({ queryKey: key, queryFn: () => listHealthIssues(domain, filters, profileUserId), enabled });
  const refresh = useCallback(() => queryClient.invalidateQueries({ queryKey: key }), [key, queryClient]);
  const getIssue = useCallback((id: string) => getHealthIssue(id, {}, profileUserId), [profileUserId]);
  return { issues: query.data ?? [], loading: query.isLoading, isError: query.isError, refetch: query.refetch, refresh, getIssue };
}
