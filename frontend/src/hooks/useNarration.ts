import { useQuery } from "@tanstack/react-query";
import { getTodayNarration } from "../api/narration";

export function useNarration() {
  const {
    data: narration = null,
    isLoading: loading,
    isError: error,
  } = useQuery({
    queryKey: ["narration"],
    queryFn: getTodayNarration,
    staleTime: 5 * 60 * 1000,
  });

  return { narration, loading, error };
}
