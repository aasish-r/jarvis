import { useCallback, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { listQuotas, logQuota } from "../api/tasks";
import { queryKeys } from "../lib/queryKeys";

/**
 * The active quota cards for one local day's period (met ones included). The
 * board gets its unmet cards inline in the whiteboard read; the Tasks week
 * summary needs its own read because it keeps stating a met week.
 *
 * The bare key family is invalidated by the `tasks` effect, and a quota log is
 * an ordinary task create, so a log refreshes this with no hand invalidation.
 */
export function useQuotas(date?: string) {
  const { data, isLoading } = useQuery({
    queryKey: queryKeys.tasks.quotas(date),
    queryFn: () => listQuotas(date),
  });

  return { quotas: data ?? [], loading: isLoading };
}

export interface QuotaLog {
  /** Log one completion for a quota's series; errors are reported via `error`. */
  log: (seriesId: string) => Promise<void>;
  /** The series whose log is in flight, or null. */
  loggingSeriesId: string | null;
  /** A quiet failure line for the surface to render, or null. */
  error: string | null;
  clearError: () => void;
}

/**
 * The one quota gesture: log a completion for today. The completion is an
 * ordinary done task, so this hook only calls the route; the declared `tasks`
 * effect invalidates the board/week caches through the axios interceptor.
 */
export function useLogQuota(): QuotaLog {
  const [loggingSeriesId, setLoggingSeriesId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const log = useCallback(async (seriesId: string) => {
    setLoggingSeriesId(seriesId);
    setError(null);
    try {
      await logQuota(seriesId);
    } catch {
      // A duplicate day or a lost response: if the write landed, the effect
      // already refreshed the reads, so this only reports the failed gesture.
      setError("Could not log it. Try again.");
    } finally {
      setLoggingSeriesId(null);
    }
  }, []);

  const clearError = useCallback(() => setError(null), []);

  return { log, loggingSeriesId, error, clearError };
}
