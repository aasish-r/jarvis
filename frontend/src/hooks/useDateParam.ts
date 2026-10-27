import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";
import {
  parseDateParam,
  writeDateParam,
  type DateParamPolicy,
} from "../lib/dateParam";
import { todayLocalIso } from "../lib/dates";

/**
 * The selected day from `?date`, plus the setter that writes it back. A thin
 * adapter over the pure date-param codec: it supplies today, owns the
 * today-elision write, and keeps navigation in history (`replace: false`).
 * Pages declare only their future-date policy.
 */
export function useDateParam(
  policy: DateParamPolicy,
): [selectedDate: string, setSelectedDate: (next: string) => void] {
  const today = todayLocalIso();
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedDate = parseDateParam(searchParams, today, policy);
  const setSelectedDate = useCallback(
    (next: string) => {
      setSearchParams(writeDateParam(searchParams, next, today), {
        replace: false,
      });
    },
    [searchParams, setSearchParams, today],
  );
  return [selectedDate, setSelectedDate];
}
