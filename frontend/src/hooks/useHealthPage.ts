import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getHealthPage, placeHealthCard } from "../api/healthPage";
import { queryKeys } from "../lib/queryKeys";
import type {
  HealthCardData,
  HealthCardPlacement,
  HealthPage,
} from "../types/healthPage";
import { useToast } from "../ui";
import { useHealthApi } from "./useHealthApi";

/**
 * The Health page read model for the selected profile (#555). The Health page
 * and the Health prompts above the composer share this one query, so they can
 * never disagree. Effects (`fitness`, `sleep`, `goals`, `settings`, `health`)
 * keep it fresh after the Conversation writes.
 */
export function useHealthPage(enabled = true) {
  const { profileUserId } = useHealthApi();
  return useQuery({
    queryKey: queryKeys.health.page(profileUserId ?? "self"),
    queryFn: () => getHealthPage(profileUserId),
    enabled,
  });
}

/** Pin to top / Hide one card on the selected profile. */
export function usePlaceHealthCard() {
  const { profileUserId } = useHealthApi();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      key,
      placement,
    }: {
      key: string;
      placement: HealthCardPlacement;
    }) => placeHealthCard(key, placement, profileUserId),
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.health.page() }),
  });
}

/** The condition id inside a card key (`condition:<id>`), else null. */
export function conditionIdOf(key: string): string | null {
  return key.startsWith("condition:") ? key.slice("condition:".length) : null;
}

/**
 * Done, Reopen and Delete on a condition (#576).
 *
 * Delete is a soft delete: the card leaves the page at once, an Undo toast
 * offers the way back, and there is no confirmation. If the server refuses,
 * the card returns and a plain error says so. Done and Reopen move the
 * condition between its card and the "Resolved:" line.
 */
export function useConditionActions() {
  const api = useHealthApi();
  const queryClient = useQueryClient();
  const toast = useToast();
  const pageKey = queryKeys.health.page(api.profileUserId ?? "self");
  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: queryKeys.health.page() });

  const done = async (id: string) => {
    try {
      await api.resolveHealthIssue(id);
    } catch {
      toast({
        tone: "danger",
        message: "Couldn’t mark it done. Try again.",
      });
    }
    await refresh();
  };

  const reopen = async (id: string) => {
    try {
      await api.reopenHealthIssue(id);
    } catch {
      toast({ tone: "danger", message: "Couldn’t reopen it. Try again." });
    }
    await refresh();
  };

  const remove = async (card: HealthCardData) => {
    const id = conditionIdOf(card.key);
    if (!id) return;
    const before = queryClient.getQueryData<HealthPage>(pageKey);
    queryClient.setQueryData<HealthPage | undefined>(pageKey, (page) =>
      page
        ? {
            ...page,
            cards: page.cards.filter((c) => c.key !== card.key),
            needs_attention: page.needs_attention.filter(
              (row) => row.card_key !== card.key,
            ),
            today: page.today.filter((row) => row.card_key !== card.key),
          }
        : page,
    );
    try {
      await api.deleteHealthIssue(id);
    } catch {
      queryClient.setQueryData(pageKey, before);
      toast({
        tone: "danger",
        message: `Couldn’t delete ${card.title}. It is still here.`,
      });
      await refresh();
      return;
    }
    toast({
      message: `Deleted ${card.title}.`,
      actionLabel: "Undo",
      onAction: () => {
        api
          .restoreHealthIssue(id)
          .catch(() =>
            toast({
              tone: "danger",
              message: `Couldn’t bring ${card.title} back. Try again.`,
            }),
          )
          .finally(() => void refresh());
      },
    });
    await refresh();
  };

  return { done, reopen, remove };
}
