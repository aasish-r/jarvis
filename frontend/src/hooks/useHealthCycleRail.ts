import { useQuery } from "@tanstack/react-query";
import { queryKeys } from "../lib/queryKeys";
import { useHealthApi } from "./useHealthApi";

export function useHealthCycleRail(
  dateFrom: string,
  dateTo: string,
  enabled = true,
) {
  const api = useHealthApi();
  const query = useQuery({
    queryKey: queryKeys.health.cycleRail(api.profileUserId, dateFrom, dateTo),
    queryFn: () => api.getHealthConnectRail(dateFrom, dateTo),
    enabled,
  });
  return { rail: query.data, loading: query.isLoading, isError: query.isError };
}
