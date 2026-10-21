import { Button, Card, EmptyState, Heading, LoadingText, Text } from "../ui";
import { useWellbeingPanel } from "../hooks/useWellbeingPanel";
import { formatRelative } from "../lib/dates";

/**
 * One concern of the Wellbeing settings (#202): the devices linked for
 * attention tracking, and revoking them.
 */
export function WellbeingDevicesCard() {
  const { activeDevices, devicesLoading, revokeDevice, isRevokingDevice } =
    useWellbeingPanel();

  return (
    <Card as="section" padding="lg" aria-labelledby="wellbeing-devices-heading">
      <Heading id="wellbeing-devices-heading" variant="section">
        Linked devices
      </Heading>
      {devicesLoading ? (
        <LoadingText className="mt-3" />
      ) : activeDevices.length === 0 ? (
        <EmptyState className="mt-3">No devices linked yet.</EmptyState>
      ) : (
        <ul className="mt-3 space-y-1.5">
          {activeDevices.map((device) => (
            <li
              key={device.id}
              className="flex items-center justify-between gap-3 rounded-md border border-border-subtle px-3 py-2"
            >
              <div className="min-w-0">
                <Text as="p" variant="body-strong" className="truncate">
                  {device.name}
                </Text>
                <Text as="p" variant="label" className="mt-0.5">
                  Last seen {formatRelative(device.last_seen_at)}
                </Text>
              </div>
              <Button
                variant="ghost"
                size="sm"
                disabled={isRevokingDevice}
                onClick={() => {
                  revokeDevice(device.id);
                }}
              >
                Revoke
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
