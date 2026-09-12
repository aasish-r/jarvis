import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  archiveGuideline,
  createGuideline,
  listGuidelines,
  updateGuideline,
} from "../api/guidelines";
import type { Guideline, GuidelineCreate, GuidelinePatch } from "../types/guidelines";

const QUERY_KEY = ["guidelines", "active"] as const;

export function useGuidelines() {
  const queryClient = useQueryClient();

  const query = useQuery({
    queryKey: QUERY_KEY,
    queryFn: () => listGuidelines("active"),
  });

  const guidelines: Guideline[] = query.data ?? [];

  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: QUERY_KEY });

  const create = useMutation({
    mutationFn: (payload: GuidelineCreate) => createGuideline(payload),
    onSuccess: invalidate,
  });

  const update = useMutation<
    Guideline,
    Error,
    { id: string; patch: GuidelinePatch },
    { previous: Guideline[] | undefined }
  >({
    mutationFn: ({ id, patch }) => updateGuideline(id, patch),
    onMutate: async ({ id, patch }) => {
      await queryClient.cancelQueries({ queryKey: QUERY_KEY });
      const previous = queryClient.getQueryData<Guideline[]>(QUERY_KEY);
      queryClient.setQueryData<Guideline[]>(QUERY_KEY, (old) =>
        (old ?? []).map((g) => (g.id === id ? { ...g, ...patch } : g)),
      );
      return { previous };
    },
    onError: (_err, _vars, context) => {
      if (context?.previous) {
        queryClient.setQueryData(QUERY_KEY, context.previous);
      }
    },
    onSettled: invalidate,
  });

  const archive = useMutation<
    void,
    Error,
    string,
    { previous: Guideline[] | undefined }
  >({
    mutationFn: (id: string) => archiveGuideline(id),
    onMutate: async (id) => {
      await queryClient.cancelQueries({ queryKey: QUERY_KEY });
      const previous = queryClient.getQueryData<Guideline[]>(QUERY_KEY);
      queryClient.setQueryData<Guideline[]>(QUERY_KEY, (old) =>
        (old ?? []).filter((g) => g.id !== id),
      );
      return { previous };
    },
    onError: (_err, _id, context) => {
      if (context?.previous) {
        queryClient.setQueryData(QUERY_KEY, context.previous);
      }
    },
    onSettled: invalidate,
  });

  return {
    guidelines,
    loading: query.isLoading,
    isError: query.isError,
    refetch: query.refetch,
    create: create.mutateAsync,
    update: update.mutateAsync,
    archive: archive.mutateAsync,
  };
}
