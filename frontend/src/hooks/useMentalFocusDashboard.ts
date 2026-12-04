import { useQuery } from "@tanstack/react-query";
import { getMentalFocusDashboard, getMentalFocusOverview } from "../api/mental";
import { queryKeys } from "../lib/queryKeys";

export function useMentalFocusOverview(date: string, weeks = 2) {
  return useQuery({
    queryKey: queryKeys.mental.focusOverview(date, weeks),
    queryFn: () => getMentalFocusOverview(date, weeks),
    staleTime: 30_000,
  });
}

export function useMentalFocusDashboard(date: string) {
  return useQuery({
    queryKey: queryKeys.mental.focusDashboard(date),
    queryFn: () => getMentalFocusDashboard(date),
    staleTime: 30_000,
  });
}
