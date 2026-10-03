import { useQuery } from "@tanstack/react-query";
import { listCalendars } from "../api/gcal";
import { queryKeys } from "../lib/queryKeys";

export function useGCalCalendars() {
  return useQuery({
    queryKey: queryKeys.gcal.calendars(),
    queryFn: listCalendars,
    staleTime: 30_000,
    refetchOnWindowFocus: true,
  });
}
