import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deleteBleedDay, deleteCycle, endCycle, getBleedDays, getCycleContext, putBleedDay, startCycle } from "../api/health";
import { formatLocalDate, todayLocalIso } from "../lib/dates";
import type { BleedDayUpsert } from "../types/health";

const emptyDays: never[] = [];

export function usePeriod(month: Date) {
  const queryClient = useQueryClient();
  const dateFrom = formatLocalDate(new Date(month.getFullYear(), month.getMonth(), 1));
  const dateTo = formatLocalDate(new Date(month.getFullYear(), month.getMonth() + 1, 0));
  const query = useQuery({
    queryKey: ["health", "period", dateFrom],
    queryFn: () => getBleedDays(dateFrom, dateTo > todayLocalIso() ? todayLocalIso() : dateTo),
  });
  const context = useQuery({
    queryKey: ["health", "period-context", dateFrom],
    queryFn: () => getCycleContext(dateFrom, dateTo > todayLocalIso() ? todayLocalIso() : dateTo),
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["health", "period"] });
  const save = useMutation({ mutationFn: ({ date, payload }: { date: string; payload: BleedDayUpsert }) => putBleedDay(date, payload), onSuccess: refresh });
  const remove = useMutation({ mutationFn: (date: string) => deleteBleedDay(date), onSuccess: refresh });
  const start = useMutation({ mutationFn: (date: string) => startCycle(date), onSuccess: refresh });
  const end = useMutation({ mutationFn: ({ startDate, endDate }: { startDate: string; endDate: string | null }) => endCycle(startDate, endDate), onSuccess: refresh });
  const removeCycle = useMutation({ mutationFn: (date: string) => deleteCycle(date), onSuccess: refresh });
  return { days: query.data ?? emptyDays, context: context.data, save, remove, start, end, removeCycle };
}
