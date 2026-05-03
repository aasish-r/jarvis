import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  approveSuggestion,
  dismissSuggestion,
  editSuggestion,
  getCount,
  listPending,
} from "../api/suggestions";

export function useSuggestions() {
  const queryClient = useQueryClient();

  const { data: suggestions = [], isLoading: loading } = useQuery({
    queryKey: ["suggestions"],
    queryFn: listPending,
  });

  const { data: count = 0 } = useQuery({
    queryKey: ["suggestionsCount"],
    queryFn: getCount,
  });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["suggestions"] });
    queryClient.invalidateQueries({ queryKey: ["suggestionsCount"] });
  };

  const approveMut = useMutation({
    mutationFn: approveSuggestion,
    onSuccess: invalidate,
  });

  const dismissMut = useMutation({
    mutationFn: dismissSuggestion,
    onSuccess: invalidate,
  });

  const editMut = useMutation({
    mutationFn: ({ id, bodyText }: { id: string; bodyText: string }) =>
      editSuggestion(id, bodyText),
    onSuccess: invalidate,
  });

  return {
    suggestions,
    count,
    loading,
    approve: approveMut.mutateAsync,
    dismiss: dismissMut.mutateAsync,
    edit: (id: string, bodyText: string) =>
      editMut.mutateAsync({ id, bodyText }),
    refresh: invalidate,
  };
}
