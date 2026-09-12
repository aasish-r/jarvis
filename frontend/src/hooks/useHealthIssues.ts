import { useCallback, useMemo } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { HealthDomain, HealthIssueListStatus } from "../types/health";
import { useHealthApi } from "./useHealthApi";

export function useHealthIssues(domain: HealthDomain, filters: { date_from?: string; date_to?: string; category?: string; status?: HealthIssueListStatus } = {}, enabled = true) {
  const api = useHealthApi();
  const queryClient = useQueryClient();
  const key = useMemo(() => ["health", "issues", domain, filters, api.profileUserId] as const, [domain, filters, api.profileUserId]);
  const query = useQuery({ queryKey: key, queryFn: () => api.listHealthIssues(domain, filters), enabled });
  const refresh = useCallback(() => queryClient.invalidateQueries({ queryKey: key }), [key, queryClient]);
  const getIssue = useCallback((id: string) => api.getHealthIssue(id, {}), [api]);
  return { issues: query.data ?? [], loading: query.isLoading, isError: query.isError, refetch: query.refetch, refresh, getIssue };
}
