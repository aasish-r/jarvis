import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getProfile, putProfile } from "../api/profile";
import { queryKeys } from "../lib/queryKeys";
import type { UserProfile } from "../types/profile";

export function useProfile() {
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: queryKeys.profiles(),
    queryFn: getProfile,
    staleTime: 60_000,
  });
  const mutation = useMutation({
    mutationFn: (body: Partial<UserProfile>) => putProfile(body),
    onSuccess: (data) => qc.setQueryData(queryKeys.profiles(), data),
  });
  return {
    profile: query.data,
    isLoading: query.isLoading,
    save: mutation.mutateAsync,
  };
}
