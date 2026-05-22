import { useQuery } from "@tanstack/react-query";
import { listCalendars } from "../api/gcal";

export function useGCalCalendars() {
  return useQuery({
    queryKey: ["gcal", "calendars"],
    queryFn: listCalendars,
    staleTime: 30_000,
    refetchOnWindowFocus: true,
  });
}
