import { useQuery } from "@tanstack/react-query";
import { getKcalSeries } from "../api/fitness";
import { queryKeys } from "../lib/queryKeys";
import type { KcalWindow } from "../types/fitness";

export function useKcalSeries(window: KcalWindow) {
  return useQuery({
    queryKey: queryKeys.fitness.kcal(window),
    queryFn: () => getKcalSeries(window),
    staleTime: 60_000,
  });
}
