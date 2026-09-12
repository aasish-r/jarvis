import { useQuery } from "@tanstack/react-query";
import { useHealthApi } from "./useHealthApi";

export function useHealthCycleRail(dateFrom: string, dateTo: string, enabled = true) {
  const api = useHealthApi();
  const query = useQuery({
    queryKey: ["health-connect", "rail", api.profileUserId, dateFrom, dateTo],
    queryFn: () => api.getHealthConnectRail(dateFrom, dateTo),
    enabled,
  });
  return { rail: query.data, loading: query.isLoading, isError: query.isError };
}
