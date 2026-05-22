import { useQuery } from "@tanstack/react-query";
import { getConnection } from "../api/gcal";

export function useGCalConnection() {
  return useQuery({
    queryKey: ["gcal", "connection"],
    queryFn: getConnection,
    staleTime: 30_000,
    refetchOnWindowFocus: true,
    refetchInterval: 60_000,
  });
}
