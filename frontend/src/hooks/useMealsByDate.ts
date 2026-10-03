import { useQuery } from "@tanstack/react-query";
import { getMeals } from "../api/fitness";
import { queryKeys } from "../lib/queryKeys";

export function useMealsByDate(date: string) {
  return useQuery({
    queryKey: queryKeys.fitness.meals(date),
    queryFn: () => getMeals(date),
    staleTime: 30_000,
  });
}
