import { useQuery } from "@tanstack/react-query";
import { listGoalProgress } from "../api/goals";
import { queryKeys } from "../lib/queryKeys";

/** A goal's progress notes, newest date first (ties: newest created first). */
export function useGoalProgress(goalId: string) {
  return useQuery({
    queryKey: queryKeys.goalProgressForGoal(goalId),
    queryFn: async () => {
      const entries = await listGoalProgress(goalId);
      return [...entries].sort(
        (a, b) =>
          b.date.localeCompare(a.date) ||
          b.created_at.localeCompare(a.created_at),
      );
    },
    // Other writers (API, background journal extraction, another tab) send no
    // Effects to this browser, so the dialog refetches every time it opens.
    staleTime: 0,
  });
}
