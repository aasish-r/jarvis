import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { closeLimitation, listLimitations } from "../api/limitations";

const LIST_KEY = ["limitations", "open"] as const;

export function useLimitations() {
  const queryClient = useQueryClient();

  const listQuery = useQuery({
    queryKey: LIST_KEY,
    queryFn: () => listLimitations("open"),
  });

  const close = useMutation({
    mutationFn: (id: string) => closeLimitation(id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: LIST_KEY });
    },
  });

  return {
    limitations: listQuery.data ?? [],
    loading: listQuery.isLoading,
    isError: listQuery.isError,
    refetch: listQuery.refetch,
    close: close.mutateAsync,
  };
}
