import { useQuery } from "@tanstack/react-query";
import { getHealthTimeline } from "../api/health";

export function useHealthTimeline(filters: { date_from?: string; date_to?: string }) {
  const query = useQuery({
    queryKey: ["health", "timeline", filters],
    queryFn: () => getHealthTimeline(filters),
  });
  return { items: query.data ?? [], loading: query.isLoading, isError: query.isError };
}
