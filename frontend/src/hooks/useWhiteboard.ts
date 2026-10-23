import { useQuery } from "@tanstack/react-query";
import { getWhiteboard } from "../api/whiteboard";
import { queryKeys } from "../lib/queryKeys";

/**
 * The board's one read. The view self-fetches because the idle home has no
 * Assistant payload; a `date` (from the View Reference params) resolves that
 * user-local day instead of the user's today.
 *
 * Server-declared `tasks` effects invalidate `queryKeys.tasks.whiteboard()`, so
 * a board or task write elsewhere refreshes this query with no hand wiring.
 */
export function useWhiteboard(date?: string) {
  const { data, isLoading } = useQuery({
    queryKey: queryKeys.tasks.whiteboard(date),
    queryFn: () => getWhiteboard({ date }),
  });

  return {
    board: data ?? null,
    loading: isLoading,
  };
}
