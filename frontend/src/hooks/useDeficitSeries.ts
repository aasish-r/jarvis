import { useQuery } from "@tanstack/react-query";
import { getDeficitSeries } from "../api/fitness";
import type { DeficitWindow } from "../types/fitness";

export function useDeficitSeries(window: DeficitWindow) {
  return useQuery({
    queryKey: ["fitness", "deficit", window],
    queryFn: () => getDeficitSeries(window),
    staleTime: 60_000,
  });
}
