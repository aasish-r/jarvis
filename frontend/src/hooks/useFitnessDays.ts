import { useQuery } from "@tanstack/react-query";
import { getFitnessDays } from "../api/fitness";

export function useFitnessDays(from: string, to: string) {
  return useQuery({
    queryKey: ["fitness", "days", from, to],
    queryFn: () => getFitnessDays(from, to),
    staleTime: 30_000,
  });
}
