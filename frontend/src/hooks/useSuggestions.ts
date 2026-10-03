import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  approveSuggestion,
  dismissSuggestion,
  editSuggestion,
  editPlanningSuggestion,
  getCount,
  listPending,
} from "../api/suggestions";
import { confirmHealthSuggestion } from "../api/health";
import { queryKeys } from "../lib/queryKeys";
import type { HealthSuggestion } from "../types/health";

export function useConfirmHealthSuggestion() {
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: HealthSuggestion }) =>
      confirmHealthSuggestion(id, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.suggestions.list() });
      queryClient.invalidateQueries({ queryKey: queryKeys.suggestions.count() });
    },
  });
  return (id: string, payload: HealthSuggestion) =>
    mutation.mutateAsync({ id, payload });
}

export function useSuggestions() {
  const queryClient = useQueryClient();

  const { data: suggestions = [], isLoading: loading } = useQuery({
    queryKey: queryKeys.suggestions.list(),
    queryFn: listPending,
  });

  const { data: count = 0 } = useQuery({
    queryKey: queryKeys.suggestions.count(),
    queryFn: getCount,
  });

  // Suggestion materializers write domain records (fitness, nutrition, …)
  // whose services do not yet declare effects on this path.
  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: queryKeys.fitness.all() });
  };

  const onError = (action: string) => (err: unknown) => {
    const detail =
      (err as { response?: { data?: { detail?: string } } })?.response?.data
        ?.detail ??
      (err as Error)?.message ??
      "Unknown error";
    alert(`Couldn't ${action} suggestion: ${detail}`);
  };

  const approveMut = useMutation({
    mutationFn: approveSuggestion,
    onSuccess: invalidate,
    onError: onError("approve"),
  });

  const dismissMut = useMutation({
    mutationFn: dismissSuggestion,
    onSuccess: invalidate,
    onError: onError("dismiss"),
  });

  const editMut = useMutation({
    mutationFn: ({ id, bodyText }: { id: string; bodyText: string }) =>
      editSuggestion(id, bodyText),
    onSuccess: invalidate,
    onError: onError("edit"),
  });
  const editPlanningMut = useMutation({
    mutationFn: ({ id, parsedData }: { id: string; parsedData: Record<string, unknown> }) =>
      editPlanningSuggestion(id, parsedData),
    onSuccess: invalidate,
    onError: onError("edit"),
  });

  return {
    suggestions,
    count,
    loading,
    approve: approveMut.mutateAsync,
    dismiss: dismissMut.mutateAsync,
    edit: (id: string, bodyText: string) =>
      editMut.mutateAsync({ id, bodyText }),
    editPlanning: (id: string, parsedData: Record<string, unknown>) =>
      editPlanningMut.mutateAsync({ id, parsedData }),
  };
}
