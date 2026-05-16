import { useQuery } from "@tanstack/react-query";
import { getDashboard } from "../api/fitness";

export function useFitnessDashboard(date: string) {
  return useQuery({
    queryKey: ["fitness", "dashboard", date],
    queryFn: () => getDashboard(date),
    staleTime: 30_000,
  });
}
