import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { seedCoachingCheckBack } from "../api/conversation";
import type { InAppNotification } from "../api/notifications";
import { useNotificationInbox } from "../hooks/useNotificationInbox";
import { useSuggestions } from "../hooks/useSuggestions";
import { usePlanningSuggestions } from "../hooks/usePlanningSuggestions";
import {
  bellRank,
  CARD_NAME,
  COACHING_CHECK_BACK,
  moneyQueueRemaining,
  STATEMENT_UNLOCK,
  suggestionBellRank,
} from "../lib/coachingBell";
import { applyEffects } from "../lib/effects";
import type { Suggestion } from "../types/api";
import { OptionRow, Popover, ShellIconButton, Text } from "../ui";
import { BellCard } from "./BellCard";
import { NextDayPlanningReviewModal } from "./NextDayPlanningReviewModal";
import { useConversationSpine } from "./useConversationSpine";
import { CardNameItem } from "./CardNameItem";
import { StatementUnlockItem } from "./StatementUnlockItem";
import { WeeklyReflectionBellItem } from "./WeeklyReflectionBellItem";

type BellFeedItem =
  | { kind: "suggestion"; created_at: string; suggestion: Suggestion }
  | {
      kind: "notification";
      created_at: string;
      notification: InAppNotification;
    };

function feedRank(item: BellFeedItem): number {
  return item.kind === "suggestion"
    ? suggestionBellRank(item.suggestion)
    : bellRank(null);
}

interface Props {
  /**
   * Called once a suggestion has been seeded into the Conversation, so the
   * shell can make the Conversation (or its mobile Drawer) visible.
   */
  onOpenConversation?: () => void;
}

export function BellDropdown({ onOpenConversation }: Props) {
  const { suggestions, count, approve, dismiss, editPlanning } =
    useSuggestions();
  const {
    notifications,
    unreadCount,
    markRead,
    dismiss: dismissNotification,
  } = useNotificationInbox();
  const { startSuggestionReview } = useConversationSpine();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [planningNotification, setPlanningNotification] =
    useState<InAppNotification | null>(null);
  const journalDate = planningNotification
    ? new URLSearchParams(planningNotification.deep_link?.split("?")[1]).get(
        "journal_date",
      )
    : null;
  const { data: planningSuggestions = [] } =
    usePlanningSuggestions(journalDate);
  const bellRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const totalCount = count + unreadCount;
  // The bell shows a few Money questions; the rest wait on Money's "Needs a
  // look", one line away, instead of flooding the bell after a backfill.
  const moreOnMoney = moneyQueueRemaining(suggestions);
  const feed: BellFeedItem[] = [
    ...suggestions.map((suggestion) => ({
      kind: "suggestion" as const,
      created_at: suggestion.created_at,
      suggestion,
    })),
    ...notifications.map((notification) => ({
      kind: "notification" as const,
      created_at: notification.created_at,
      notification,
    })),
  ].sort(
    (a, b) =>
      feedRank(a) - feedRank(b) ||
      Date.parse(b.created_at) - Date.parse(a.created_at),
  );

  // Focus the first item when the bell opens, not on every refetch while it
  // stays open (that would pull the keyboard out of whatever the owner was on).
  useEffect(() => {
    if (!open || !panelRef.current) return;
    const focusable = panelRef.current.querySelectorAll<HTMLElement>(
      'button, [href], input, [tabindex]:not([tabindex="-1"])',
    );
    if (focusable.length > 0) focusable[0].focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- open transitions only
  }, [open]);

  /**
   * Opens a bell suggestion as a review in the Conversation (never a modal).
   *
   * A check-back keeps its own seed: it is a question, not a staged record, and
   * it is answered from the transcript. Every other type seeds the
   * `suggestions.review` Pane, which makes the Conversation the review surface.
   * If the server says the item was resolved/expired elsewhere, refresh the bell
   * instead of inventing a conversation.
   */
  async function openSuggestion(suggestion: Suggestion) {
    setOpen(false);
    if (suggestion.type === COACHING_CHECK_BACK) {
      try {
        // `seedCoachingCheckBack` reconciles the Conversation and suggestion
        // caches itself; the seed route declares no server effect because the
        // Conversation cache is client-owned.
        await seedCoachingCheckBack(suggestion.id);
        onOpenConversation?.();
        navigate("/");
      } catch {
        // The server may have resolved or expired the check-back before
        // rejecting, so refresh the bell rather than leaving a dead card.
        await applyEffects(queryClient, [{ resource: "suggestions" }]);
      }
      return;
    }
    try {
      await startSuggestionReview(suggestion.id);
      onOpenConversation?.();
      navigate("/");
    } catch {
      // Already resolved (409), gone (404), or otherwise unopenable: refresh the
      // bell so the dead card disappears instead of opening an empty review.
      await applyEffects(queryClient, [{ resource: "suggestions" }]);
    }
  }

  return (
    <>
      <ShellIconButton
        ref={bellRef}
        onClick={() => setOpen((current) => !current)}
        className="relative"
        label={`Notifications${totalCount > 0 ? `, ${totalCount} pending` : ""}`}
        aria-haspopup="menu"
        aria-expanded={open}
      >
        <svg
          className="w-5 h-5"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={1.5}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M14.857 17.082a23.848 23.848 0 0 0 5.454-1.31A8.967 8.967 0 0 1 18 9.75V9A6 6 0 0 0 6 9v.75a8.967 8.967 0 0 1-2.312 6.022c1.733.64 3.56 1.085 5.455 1.31m5.714 0a24.255 24.255 0 0 1-5.714 0m5.714 0a3 3 0 1 1-5.714 0"
          />
        </svg>
        {totalCount > 0 && (
          <span className="absolute -top-1 -right-1 w-3.5 h-3.5 bg-accent-red text-white text-micro font-medium rounded-full flex items-center justify-center">
            {totalCount > 9 ? "9+" : totalCount}
          </span>
        )}
      </ShellIconButton>

      <Popover
        open={open}
        onClose={() => setOpen(false)}
        anchorRef={bellRef}
        align="end"
        width={380}
        padded={false}
        panelRef={panelRef}
        className="max-h-[560px] max-w-[calc(100vw-2rem)] overflow-y-auto"
      >
        <div className="px-4 py-3 border-b border-border-subtle flex items-center justify-between">
          <span className="text-sm font-medium text-text-primary">
            Notifications
          </span>
          <span className="text-sm text-text-dim">{totalCount}</span>
        </div>

        {feed.length === 0 ? (
          <p className="px-4 py-8 text-sm italic text-text-dim text-center">
            No notifications
          </p>
        ) : (
          feed.map((item) =>
            item.kind === "suggestion" &&
            item.suggestion.type === STATEMENT_UNLOCK ? (
              <StatementUnlockItem
                key={item.suggestion.id}
                suggestion={item.suggestion}
              />
            ) : item.kind === "suggestion" &&
              item.suggestion.type === CARD_NAME ? (
              <CardNameItem
                key={item.suggestion.id}
                suggestion={item.suggestion}
                onDismiss={dismiss}
              />
            ) : item.kind === "suggestion" ? (
              <BellCard
                key={item.suggestion.id}
                suggestion={item.suggestion}
                onOpen={() => {
                  void openSuggestion(item.suggestion);
                }}
              />
            ) : (
              <WeeklyReflectionBellItem
                key={item.notification.id}
                notification={item.notification}
                onDismiss={dismissNotification}
                onOpen={() => {
                  if (item.notification.kind === "next_day_plan") {
                    setOpen(false);
                    setPlanningNotification(item.notification);
                    return;
                  }
                  void markRead(item.notification.id).then(() => {
                    setOpen(false);
                    if (item.notification.deep_link)
                      navigate(item.notification.deep_link);
                  });
                }}
              />
            ),
          )
        )}
        {moreOnMoney > 0 && (
          <OptionRow
            variant="flush"
            className="rounded-none px-4 py-3"
            onClick={() => {
              setOpen(false);
              navigate("/money?filter=review");
            }}
          >
            <Text variant="muted">
              {moreOnMoney === 1
                ? "1 more on Money ›"
                : `${moreOnMoney} more on Money ›`}
            </Text>
          </OptionRow>
        )}
      </Popover>

      {planningNotification && (
        <NextDayPlanningReviewModal
          suggestions={planningSuggestions}
          onClose={() => setPlanningNotification(null)}
          onApprove={approve}
          onDismiss={dismiss}
          onEdit={editPlanning}
          onContinue={() =>
            void markRead(planningNotification.id).then(() => {
              const link = planningNotification.deep_link;
              setPlanningNotification(null);
              if (link) navigate(link);
            })
          }
        />
      )}
    </>
  );
}
