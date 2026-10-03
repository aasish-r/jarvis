import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { listChannels, removeChannel } from "../api/notifications";
import { useWebPush } from "../hooks/useWebPush";
import { queryKeys } from "../lib/queryKeys";

export function NotificationsPanel() {
  const { status, enable } = useWebPush();
  const { data: channels = [], refetch } = useQuery({
    queryKey: queryKeys.notifications.channels(),
    queryFn: listChannels,
  });

  useEffect(() => {
    if (status === "granted") {
      void refetch();
    }
  }, [refetch, status]);

  const label =
    status === "granted"
      ? "Notifications enabled on this device"
      : status === "denied"
        ? "Permission denied in your browser"
        : status === "requesting"
          ? "Asking..."
          : "Enable notifications on this device";

  return (
    <section className="rounded-lg border border-border-default bg-bg-card p-4">
      <h2 className="mb-3 font-serif text-lg text-text-primary">
        Notifications
      </h2>
      <button
        type="button"
        onClick={() => {
          void enable();
        }}
        disabled={status === "requesting" || status === "granted"}
        className="rounded bg-accent-gold px-3 py-1.5 text-sm text-black disabled:opacity-50"
      >
        {label}
      </button>
      {channels.length > 0 ? (
        <ul className="mt-3 space-y-1 text-sm text-text-secondary">
          {channels.map((channel) => (
            <li
              key={channel.id}
              className="flex items-center justify-between gap-3"
            >
              <span>{channel.platform || channel.kind}</span>
              <button
                type="button"
                className="text-xs underline"
                onClick={() => {
                  void removeChannel(channel.id).then(() => refetch());
                }}
              >
                remove
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
