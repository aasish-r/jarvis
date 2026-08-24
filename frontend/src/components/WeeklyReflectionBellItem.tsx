import type { InAppNotification } from "../api/notifications";

interface Props {
  notification: InAppNotification;
  onOpen: () => void;
  onDismiss: (id: string) => Promise<unknown>;
}

export function WeeklyReflectionBellItem({ notification, onOpen, onDismiss }: Props) {
  return (
    <article className="border-b border-border-subtle">
      <button
        type="button"
        onClick={onOpen}
        aria-label={notification.title}
        className="w-full px-4 py-3 text-left hover:bg-bg-chip"
      >
        <span className="text-[9px] uppercase tracking-[0.1em] text-text-dim">
          {notification.kind === "next_day_plan" ? "Plan tomorrow" : "Weekly reflection"}
        </span>
        <p className="mt-1 text-sm font-medium text-text-primary">
          {notification.title}
        </p>
        <p className="mt-1 text-xs text-text-muted">{notification.body}</p>
      </button>
      <button
        type="button"
        onClick={() => void onDismiss(notification.id)}
        aria-label={`Dismiss ${notification.kind === "next_day_plan" ? "plan tomorrow" : "weekly reflection"}`}
        className="mx-4 mb-3 text-xs text-text-dim hover:text-text-primary"
      >
        Dismiss
      </button>
    </article>
  );
}
