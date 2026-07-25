import { useQuery, useQueryClient } from "@tanstack/react-query";
import { getHealthIssue, listHealthIssues } from "../api/health";
import type { HealthDomain } from "../types/health";

export function useHealthIssues(domain: HealthDomain, filters: { date_from?: string; date_to?: string; category?: string } = {}) {
  const queryClient = useQueryClient();
  const key = ["health", "issues", domain, filters] as const;
  const query = useQuery({ queryKey: key, queryFn: () => listHealthIssues(domain, filters) });
  return { issues: query.data ?? [], loading: query.isLoading, isError: query.isError, refetch: query.refetch, refresh: () => queryClient.invalidateQueries({ queryKey: ["health", "issues", domain] }), getIssue: getHealthIssue };
}
