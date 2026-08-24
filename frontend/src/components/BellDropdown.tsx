import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import type { InAppNotification } from "../api/notifications";
import { useNotificationInbox } from "../hooks/useNotificationInbox";
import { useSuggestions } from "../hooks/useSuggestions";
import { usePlanningSuggestions } from "../hooks/usePlanningSuggestions";
import type { Suggestion } from "../types/api";
import { BellCard } from "./BellCard";
import { SuggestionReviewModal } from "./SuggestionReviewModal";
import { NextDayPlanningReviewModal } from "./NextDayPlanningReviewModal";
import { WeeklyReflectionBellItem } from "./WeeklyReflectionBellItem";

type BellFeedItem =
  | { kind: "suggestion"; created_at: string; suggestion: Suggestion }
  | {
      kind: "notification";
      created_at: string;
      notification: InAppNotification;
    };

export function BellDropdown() {
  const { suggestions, count, approve, dismiss, edit, editPlanning } = useSuggestions();
  const { notifications, unreadCount, markRead, dismiss: dismissNotification } = useNotificationInbox();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [selectedSuggestion, setSelectedSuggestion] = useState<Suggestion | null>(null);
  const [planningNotification, setPlanningNotification] = useState<InAppNotification | null>(null);
  const journalDate = planningNotification
    ? new URLSearchParams(planningNotification.deep_link?.split("?")[1]).get("journal_date")
    : null;
  const { data: planningSuggestions = [] } = usePlanningSuggestions(journalDate);
  const ref = useRef<HTMLDivElement>(null);
  const bellRef = useRef<HTMLButtonElement>(null);
  const totalCount = count + unreadCount;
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
  ].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));

  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    if (open) document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [open]);

  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setOpen(false);
      }
    }
    if (open) document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [open]);

  useEffect(() => {
    if (!open || !ref.current) return;
    const focusable = ref.current.querySelectorAll<HTMLElement>(
      'button, [href], input, [tabindex]:not([tabindex="-1"])',
    );
    if (focusable.length > 0) focusable[0].focus();
  }, [open, suggestions]);

  function closeSuggestion() {
    setSelectedSuggestion(null);
    requestAnimationFrame(() => bellRef.current?.focus());
  }

  return (
    <div className="relative" ref={ref}>
      <button
        ref={bellRef}
        onClick={() => {
          const next = !open;
          setOpen(next);
        }}
        className="relative text-text-muted hover:text-text-primary"
        aria-label={`Notifications${totalCount > 0 ? `, ${totalCount} pending` : ""}`}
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
          <span className="absolute -top-1 -right-1 w-3.5 h-3.5 bg-accent-red text-white text-[9px] font-medium rounded-full flex items-center justify-center">
            {totalCount > 9 ? "9+" : totalCount}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 top-full mt-2 w-[380px] max-w-[calc(100vw-2rem)] max-h-[560px] overflow-y-auto bg-bg-card border border-border-default rounded-lg shadow-floating z-50">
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
              item.kind === "suggestion" ? (
                <BellCard
                  key={item.suggestion.id}
                  suggestion={item.suggestion}
                  onOpen={() => {
                    setOpen(false);
                    setSelectedSuggestion(item.suggestion);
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
        </div>
      )}
      {selectedSuggestion && (
        <SuggestionReviewModal
          suggestion={selectedSuggestion}
          onClose={closeSuggestion}
          onApprove={async () => {
            await approve(selectedSuggestion.id);
            closeSuggestion();
          }}
          onDismiss={async () => {
            await dismiss(selectedSuggestion.id);
            closeSuggestion();
          }}
          onEdit={async (text) => {
            await edit(selectedSuggestion.id, text);
          }}
        />
      )}
      {planningNotification && (
        <NextDayPlanningReviewModal
          suggestions={planningSuggestions}
          onClose={() => setPlanningNotification(null)}
          onApprove={approve}
          onDismiss={dismiss}
          onEdit={editPlanning}
          onContinue={() => void markRead(planningNotification.id).then(() => { const link = planningNotification.deep_link; setPlanningNotification(null); if (link) navigate(link); })}
        />
      )}
    </div>
  );
}
