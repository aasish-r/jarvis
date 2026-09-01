import { useQuery, useQueryClient } from "@tanstack/react-query";
import { getHealthIssue, listHealthIssues } from "../api/health";
import type { HealthDomain, HealthIssueListStatus } from "../types/health";

export function useHealthIssues(domain: HealthDomain, filters: { date_from?: string; date_to?: string; category?: string; status?: HealthIssueListStatus } = {}, enabled = true, profileUserId?: string) {
  const queryClient = useQueryClient();
  const key = ["health", "issues", domain, filters, profileUserId] as const;
  const query = useQuery({ queryKey: key, queryFn: () => listHealthIssues(domain, filters, profileUserId), enabled });
  return { issues: query.data ?? [], loading: query.isLoading, isError: query.isError, refetch: query.refetch, refresh: () => queryClient.invalidateQueries({ queryKey: ["health", "issues", domain, profileUserId] }), getIssue: (id: string) => getHealthIssue(id, {}, profileUserId) };
}
