import { useQuery } from "@tanstack/react-query";
import { getConnection } from "../api/gcal";
import { queryKeys } from "../lib/queryKeys";

export function useGCalConnection() {
  return useQuery({
    queryKey: queryKeys.gcal.connection(),
    queryFn: getConnection,
    staleTime: 30_000,
    refetchOnWindowFocus: true,
    refetchInterval: 60_000,
  });
}
