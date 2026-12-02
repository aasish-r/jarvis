import { useQuery } from "@tanstack/react-query";
import { getGoalHistory } from "../api/progress";
import { formatLocalDate, todayLocalIso } from "../lib/dates";
import { queryKeys } from "../lib/queryKeys";
import type { GoalHistoryResponse } from "../types/progress";

/** The owner's local month of an ISO date, as `YYYY-MM` (never derived from UTC). */
export function monthOf(iso: string): string {
  return iso.slice(0, 7);
}

/** The owner's current local month, as `YYYY-MM`. */
export function currentLocalMonth(): string {
  return monthOf(todayLocalIso());
}

/** First and last local date of a `YYYY-MM` month. */
export function monthWindow(month: string): { start: string; end: string } {
  const [year, mon] = month.split("-").map(Number);
  return {
    start: `${month}-01`,
    end: formatLocalDate(new Date(year, mon, 0)),
  };
}

/**
 * A goal's history for one local month (#554): the read the Goals page's History
 * and Progress notes sections share, so both cost one request per goal and
 * month. The `tasks`, `goals` and `progress` Effects refresh it; other writers
 * (background Journal extraction, the API, another tab) send this browser no
 * Effect, so it also refetches whenever a section mounts (`staleTime: 0`).
 */
export function useGoalHistory(goalId: string, month: string) {
  const { start, end } = monthWindow(month);
  return useQuery<GoalHistoryResponse>({
    queryKey: queryKeys.progress.goalHistory(goalId, month),
    queryFn: () => getGoalHistory({ goalId, start, end }),
    staleTime: 0,
  });
}
