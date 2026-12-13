import { useQuery } from "@tanstack/react-query";
import { queryKeys } from "../lib/queryKeys";
import { useHealthApi } from "./useHealthApi";

/**
 * One condition with all its episodes (notes included). The condition's notes
 * and its Episodes ▾ share this query, so adding a note refreshes both.
 */
export function useConditionDetail(issueId: string) {
  const api = useHealthApi();
  return useQuery({
    queryKey: [
      ...queryKeys.health.all(),
      "episodes",
      api.profileUserId ?? "self",
      issueId,
    ],
    queryFn: () => api.getHealthIssue(issueId, {}),
  });
}
