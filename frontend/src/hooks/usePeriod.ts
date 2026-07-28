import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deleteBleedDay, getBleedDays, putBleedDay } from "../api/health";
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
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["health", "period"] });
  const save = useMutation({ mutationFn: ({ date, payload }: { date: string; payload: BleedDayUpsert }) => putBleedDay(date, payload), onSuccess: refresh });
  const remove = useMutation({ mutationFn: deleteBleedDay, onSuccess: refresh });
  return { days: query.data ?? emptyDays, save, remove };
}
