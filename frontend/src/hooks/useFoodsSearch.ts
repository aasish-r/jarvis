import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { searchFoods } from "../api/foods";
import { queryKeys } from "../lib/queryKeys";

export function useFoodsSearch(query: string, limit = 10) {
  const [debounced, setDebounced] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setDebounced(query), 200);
    return () => clearTimeout(t);
  }, [query]);

  const enabled = debounced.trim().length > 0;
  return useQuery({
    queryKey: queryKeys.foods.search(debounced, limit),
    queryFn: () => searchFoods(debounced, limit),
    enabled,
    staleTime: 30_000,
  });
}
