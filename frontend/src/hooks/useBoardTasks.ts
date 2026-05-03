import { useCallback, useEffect, useState } from "react";
import { listBoardTasks } from "../api/tasks";
import type { BoardTasks } from "../types/api";

const EMPTY_BOARD: BoardTasks = {
  pending_review: [],
  confirmed: [],
  scheduled: [],
  in_progress: [],
  done: [],
  skipped: [],
};

export function useBoardTasks() {
  const [board, setBoard] = useState<BoardTasks>(EMPTY_BOARD);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const data = await listBoardTasks();
      setBoard(data);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return { board, setBoard, loading, refresh };
}
