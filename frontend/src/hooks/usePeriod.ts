import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deleteBleedDay, getBleedDays, putBleedDay } from "../api/health";
import { todayLocalIso } from "../lib/dates";
import type { BleedDayUpsert } from "../types/health";

const emptyDays: never[] = [];

function rangeStart(date: string) {
  const value = new Date(`${date}T12:00:00`);
  value.setDate(value.getDate() - 31);
  return value.toISOString().slice(0, 10);
}

export function usePeriod(selectedDate: string) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ["health", "period", selectedDate],
    queryFn: () => getBleedDays(rangeStart(selectedDate), todayLocalIso()),
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["health", "period"] });
  const save = useMutation({ mutationFn: ({ date, payload }: { date: string; payload: BleedDayUpsert }) => putBleedDay(date, payload), onSuccess: refresh });
  const remove = useMutation({ mutationFn: deleteBleedDay, onSuccess: refresh });
  return { days: query.data ?? emptyDays, save, remove };
}
