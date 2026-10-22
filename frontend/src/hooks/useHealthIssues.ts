import { useCallback, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import type { HealthDomain, HealthIssueListStatus } from "../types/health";
import { queryKeys } from "../lib/queryKeys";
import { useHealthApi } from "./useHealthApi";

export function useHealthIssues(
  domain: HealthDomain,
  filters: {
    date_from?: string;
    date_to?: string;
    category?: string;
    status?: HealthIssueListStatus;
  } = {},
  enabled = true,
) {
  const api = useHealthApi();
  const key = useMemo(
    () => queryKeys.health.issues(domain, filters, api.profileUserId),
    [domain, filters, api.profileUserId],
  );
  const query = useQuery({
    queryKey: key,
    queryFn: () => api.listHealthIssues(domain, filters),
    enabled,
  });
  const getIssue = useCallback(
    (id: string) => api.getHealthIssue(id, {}),
    [api],
  );
  return {
    issues: query.data ?? [],
    loading: query.isLoading,
    isError: query.isError,
    refetch: query.refetch,
    getIssue,
  };
}
