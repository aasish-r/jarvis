import { useQuery } from "@tanstack/react-query";
import { listBoardTasks } from "../api/tasks";
import { queryKeys } from "../lib/queryKeys";
import type { BoardTasks } from "../types/tasks";

const EMPTY_BOARD: BoardTasks = {
  pending_review: [],
  confirmed: [],
  scheduled: [],
  in_progress: [],
  done: [],
  skipped: [],
};

/**
 * The board is a plain React Query entry. Server-declared `tasks` effects
 * invalidate `queryKeys.tasks.board()`, so callers never refresh it by hand.
 */
export function useBoardTasks() {
  const { data, isLoading, refetch } = useQuery({
    queryKey: queryKeys.tasks.board(),
    queryFn: listBoardTasks,
  });

  return {
    board: data ?? EMPTY_BOARD,
    loading: isLoading,
    refresh: refetch,
  };
}
