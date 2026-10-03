import { useMutation, useQuery } from "@tanstack/react-query";
import { closeLimitation, listLimitations } from "../api/limitations";
import { queryKeys } from "../lib/queryKeys";

const LIST_KEY = queryKeys.limitations();

export function useLimitations() {
  const listQuery = useQuery({
    queryKey: LIST_KEY,
    queryFn: () => listLimitations("open"),
  });

  const close = useMutation({
    mutationFn: (id: string) => closeLimitation(id),
  });

  return {
    limitations: listQuery.data ?? [],
    loading: listQuery.isLoading,
    isError: listQuery.isError,
    refetch: listQuery.refetch,
    close: close.mutateAsync,
  };
}
