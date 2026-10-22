import type { InAppNotification } from "../api/notifications";

interface Props {
  notification: InAppNotification;
  onOpen: () => void;
  onDismiss: (id: string) => Promise<unknown>;
}

export function WeeklyReflectionBellItem({
  notification,
  onOpen,
  onDismiss,
}: Props) {
  return (
    <article className="relative border-b border-border-subtle">
      <button
        type="button"
        onClick={onOpen}
        aria-label={notification.title}
        className="w-full px-4 py-3 pr-11 text-left hover:bg-bg-chip"
      >
        <span className="text-micro uppercase tracking-label text-text-dim">
          {notification.kind === "next_day_plan"
            ? "Plan tomorrow"
            : "Weekly reflection"}
        </span>
        <p className="mt-1 text-sm font-medium text-text-primary">
          {notification.title}
        </p>
        <p className="mt-1 text-xs text-text-muted">{notification.body}</p>
      </button>
      <button
        type="button"
        onClick={() => void onDismiss(notification.id).catch(() => {})}
        aria-label={`Dismiss ${notification.kind === "next_day_plan" ? "plan tomorrow" : "weekly reflection"}`}
        className="absolute right-3 top-3 rounded p-1 text-text-dim hover:bg-bg-chip hover:text-text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-red"
      >
        <svg
          className="h-4 w-4"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={1.8}
          aria-hidden="true"
        >
          <path strokeLinecap="round" d="m6 6 12 12M18 6 6 18" />
        </svg>
      </button>
    </article>
  );
}
