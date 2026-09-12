import { useQuery } from "@tanstack/react-query";
import { getKcalSeries } from "../api/fitness";
import type { KcalWindow } from "../types/fitness";

export function useKcalSeries(window: KcalWindow) {
  return useQuery({
    queryKey: ["fitness", "kcal", window],
    queryFn: () => getKcalSeries(window),
    staleTime: 60_000,
  });
}
