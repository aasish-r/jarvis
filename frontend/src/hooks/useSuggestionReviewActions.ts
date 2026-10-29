import { useMutation } from "@tanstack/react-query";
import {
  approveSuggestion,
  dismissSuggestion,
  editSuggestion,
} from "../api/suggestions";

/**
 * The review Pane's own suggestion writes.
 *
 * The bell's `useSuggestions()` mutations report failures with a native
 * `alert()`. The Pane renders its errors inline instead (and the design system
 * forbids native alerts), so it owns the same API writes through mutations with
 * no `onError`: a rejected write throws to the Pane, which puts the server's
 * message in its existing error line. Bell behaviour is untouched.
 */
export function useSuggestionReviewActions() {
  const approveMut = useMutation({ mutationFn: approveSuggestion });
  const dismissMut = useMutation({ mutationFn: dismissSuggestion });
  const editMut = useMutation({
    mutationFn: ({ id, bodyText }: { id: string; bodyText: string }) =>
      editSuggestion(id, bodyText),
  });

  return {
    approve: (id: string) => approveMut.mutateAsync(id),
    dismiss: (id: string) => dismissMut.mutateAsync(id),
    edit: (id: string, bodyText: string) =>
      editMut.mutateAsync({ id, bodyText }),
  };
}
