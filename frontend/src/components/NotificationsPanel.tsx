import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { listChannels, removeChannel } from "../api/notifications";
import { useWebPush } from "../hooks/useWebPush";
import { queryKeys } from "../lib/queryKeys";
import { Button, Card, Heading, SectionLabel, Text } from "../ui";

/**
 * Web push for this device (#202): one enable action plus the channels Jarvis
 * can currently reach.
 */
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

  return (
    <Card as="section" padding="lg" aria-labelledby="notifications-heading">
      <SectionLabel>Delivery</SectionLabel>
      <Heading id="notifications-heading" variant="section" className="mt-1">
        Notifications
      </Heading>
      <Text variant="muted" as="p" className="mt-1">
        Enable notifications on this device, and review the channels Jarvis can
        reach.
      </Text>

      <div className="mt-4">
        {status === "granted" ? (
          <Text as="p" variant="muted">
            Notifications enabled on this device.
          </Text>
        ) : status === "denied" ? (
          <div className="space-y-2">
            <Text as="p" variant="muted">
              Permission denied in your browser.
            </Text>
            <Button size="sm" variant="ghost" onClick={() => void enable()}>
              Ask again
            </Button>
          </div>
        ) : (
          <Button
            size="sm"
            loading={status === "requesting"}
            onClick={() => {
              void enable();
            }}
          >
            {status === "requesting" ? "Asking…" : "Enable notifications"}
          </Button>
        )}
      </div>

      {channels.length > 0 ? (
        <ul className="mt-4 space-y-1.5">
          {channels.map((channel) => (
            <li
              key={channel.id}
              className="flex items-center justify-between gap-3 rounded-md border border-border-subtle px-3 py-2"
            >
              <Text as="p" variant="body">
                {channel.platform || channel.kind}
              </Text>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  void removeChannel(channel.id).then(() => refetch());
                }}
              >
                Remove
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}
