import { useQuery } from "@tanstack/react-query";
import { listBoardTasks } from "../api/tasks";
import { queryKeys } from "../lib/queryKeys";
import type { BoardTasks, TaskFilter } from "../types/tasks";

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
export function useBoardTasks(filter: TaskFilter = {}) {
  const active = Object.keys(filter).length > 0 ? filter : undefined;
  const { data, isLoading, refetch } = useQuery({
    queryKey: queryKeys.tasks.board(active),
    queryFn: () => listBoardTasks(active),
  });

  return {
    board: data?.data ?? EMPTY_BOARD,
    total: data?.total ?? null,
    loading: isLoading,
    refresh: refetch,
  };
}
