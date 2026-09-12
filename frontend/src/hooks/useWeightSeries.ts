import { useQuery } from "@tanstack/react-query";
import { getWeightSeries } from "../api/fitness";
import type { WeightWindow } from "../types/fitness";

export function useWeightSeries(window: WeightWindow) {
  return useQuery({
    queryKey: ["fitness", "weight", window],
    queryFn: () => getWeightSeries(window),
    staleTime: 60_000,
  });
}
