import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { useConversationSpine } from "../components/useConversationSpine";
import { applyEffects } from "../lib/effects";

/**
 * Follows a `/?suggestion=<id>` link (a push notification's deep link) by
 * opening that bell item in the Conversation, exactly as tapping it in the
 * bell does, then strips the param. A stale, resolved or missing item (409/404)
 * fails quietly: the bell just refreshes so a dead card disappears.
 */
export function useSuggestionDeepLink(onOpenConversation: () => void) {
  const [searchParams, setSearchParams] = useSearchParams();
  const { startSuggestionReview } = useConversationSpine();
  const queryClient = useQueryClient();
  const handled = useRef<string | null>(null);
  const suggestionId = searchParams.get("suggestion");

  useEffect(() => {
    if (!suggestionId || handled.current === suggestionId) return;
    handled.current = suggestionId;
    const next = new URLSearchParams(searchParams);
    next.delete("suggestion");
    setSearchParams(next, { replace: true });
    startSuggestionReview(suggestionId)
      .then(() => onOpenConversation())
      .catch(() => applyEffects(queryClient, [{ resource: "suggestions" }]));
  }, [
    suggestionId,
    searchParams,
    setSearchParams,
    startSuggestionReview,
    onOpenConversation,
    queryClient,
  ]);
}
