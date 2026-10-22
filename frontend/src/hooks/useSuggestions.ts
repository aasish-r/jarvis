import { useMutation, useQuery } from "@tanstack/react-query";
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
  // `confirmHealthSuggestion` reconciles the suggestion bell itself: the
  // confirm route declares `health`, and the API seam adds the client-owned
  // `suggestions` resource. Awaiting the mutation therefore means both caches
  // are settled.
  const mutation = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: HealthSuggestion }) =>
      confirmHealthSuggestion(id, payload),
  });
  return (id: string, payload: HealthSuggestion) =>
    mutation.mutateAsync({ id, payload });
}

export function useSuggestions() {
  const { data: suggestions = [], isLoading: loading } = useQuery({
    queryKey: queryKeys.suggestions.list(),
    queryFn: listPending,
  });

  const { data: count = 0 } = useQuery({
    queryKey: queryKeys.suggestions.count(),
    queryFn: getCount,
  });

  // Every write below awaits its server-declared effects at the API seam, so a
  // materializer's domain effect (fitness, tasks, health, …) is reconciled
  // before `approve`/`dismiss`/`edit` resolve. There is no client-side
  // invalidation left to do here.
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
    onError: onError("approve"),
  });

  const dismissMut = useMutation({
    mutationFn: dismissSuggestion,
    onError: onError("dismiss"),
  });

  const editMut = useMutation({
    mutationFn: ({ id, bodyText }: { id: string; bodyText: string }) =>
      editSuggestion(id, bodyText),
    onError: onError("edit"),
  });
  const editPlanningMut = useMutation({
    mutationFn: ({
      id,
      parsedData,
    }: {
      id: string;
      parsedData: Record<string, unknown>;
    }) => editPlanningSuggestion(id, parsedData),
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
