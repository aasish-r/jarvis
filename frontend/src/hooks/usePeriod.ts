import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deleteBleedDay, deleteCycle, endCycle, getBleedDays, getCycleContext, putBleedDay, startCycle } from "../api/health";
import { formatLocalDate, todayLocalIso } from "../lib/dates";
import type { BleedDayUpsert } from "../types/health";

const emptyDays: never[] = [];

export function usePeriod(month: Date, profileUserId?: string, enabled = true) {
  const queryClient = useQueryClient();
  const dateFrom = formatLocalDate(new Date(month.getFullYear(), month.getMonth(), 1));
  const dateTo = formatLocalDate(new Date(month.getFullYear(), month.getMonth() + 1, 0));
  const query = useQuery({
    queryKey: ["health", "period", profileUserId, dateFrom],
    enabled,
    queryFn: () => getBleedDays(dateFrom, dateTo > todayLocalIso() ? todayLocalIso() : dateTo, profileUserId),
  });
  const context = useQuery({
    queryKey: ["health", "period-context", profileUserId, dateFrom],
    enabled,
    queryFn: () => getCycleContext(dateFrom, dateTo > todayLocalIso() ? todayLocalIso() : dateTo, profileUserId),
  });
  const refresh = () => Promise.all([
    queryClient.invalidateQueries({ queryKey: ["health", "period", profileUserId] }),
    queryClient.invalidateQueries({ queryKey: ["health", "period-context", profileUserId] }),
    queryClient.invalidateQueries({ queryKey: ["health", "timeline", profileUserId] }),
  ]);
  const save = useMutation({ mutationFn: ({ date, payload }: { date: string; payload: BleedDayUpsert }) => putBleedDay(date, payload, profileUserId), onSuccess: refresh });
  const remove = useMutation({ mutationFn: (date: string) => deleteBleedDay(date, profileUserId), onSuccess: refresh });
  const start = useMutation({ mutationFn: (date: string) => startCycle(date, profileUserId), onSuccess: refresh });
  const end = useMutation({ mutationFn: ({ startDate, endDate }: { startDate: string; endDate: string | null }) => endCycle(startDate, endDate, profileUserId), onSuccess: refresh });
  const removeCycle = useMutation({ mutationFn: (date: string) => deleteCycle(date, profileUserId), onSuccess: refresh });
  return { days: query.data ?? emptyDays, context: context.data, save, remove, start, end, removeCycle };
}
