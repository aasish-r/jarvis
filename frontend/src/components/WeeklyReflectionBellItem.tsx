import type { InAppNotification } from "../api/notifications";

interface Props {
  notification: InAppNotification;
  onOpen: () => void;
}

export function WeeklyReflectionBellItem({ notification, onOpen }: Props) {
  return (
    <article className="border-b border-border-subtle">
      <button
        type="button"
        onClick={onOpen}
        aria-label={notification.title}
        className="w-full px-4 py-3 text-left hover:bg-bg-chip"
      >
        <span className="text-[9px] uppercase tracking-[0.1em] text-text-dim">
          Weekly reflection
        </span>
        <p className="mt-1 text-sm font-medium text-text-primary">
          {notification.title}
        </p>
        <p className="mt-1 text-xs text-text-muted">{notification.body}</p>
      </button>
    </article>
  );
}
