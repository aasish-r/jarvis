import { useQuery } from "@tanstack/react-query";
import { getHealthConnectRail } from "../api/health";

export function useHealthCycleRail(dateFrom: string, dateTo: string, profileUserId?: string, enabled = true) {
  const query = useQuery({
    queryKey: ["health-connect", "rail", profileUserId, dateFrom, dateTo],
    queryFn: () => getHealthConnectRail(dateFrom, dateTo, profileUserId),
    enabled,
  });
  return { rail: query.data, loading: query.isLoading, isError: query.isError };
}
