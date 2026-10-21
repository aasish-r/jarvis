import { useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import {
  disconnectGCal,
  getConnectAuthUrl,
  saveCalendarSelection,
  type GCalAccessRole,
  type GCalCalendar,
} from "../api/gcal";
import { useGCalConnection } from "../hooks/useGCalConnection";
import { useGCalCalendars } from "../hooks/useGCalCalendars";
import {
  Button,
  Card,
  Chip,
  Heading,
  LoadingText,
  SectionLabel,
  Text,
  Toggle,
  useToast,
} from "../ui";
import { formatRelative } from "../lib/dates";
import { GCalReauthBanner } from "./GCalReauthBanner";

function accessRoleLabel(role: GCalAccessRole): string {
  switch (role) {
    case "owner":
      return "Owner";
    case "writer":
      return "Writer";
    case "reader":
      return "Reader";
    case "freeBusyReader":
      return "Free/Busy";
  }
}

interface PanelToast {
  kind: "success" | "error" | "undo";
  text: string;
}

export function GoogleCalendarPanel() {
  const connection = useGCalConnection();
  const calendars = useGCalCalendars();

  const [pendingSelections, setPendingSelections] = useState<Set<string>>(
    new Set(),
  );
  const [redirecting, setRedirecting] = useState(false);
  const toast = useToast();
  // Reset pendingSelections when the server calendars data identity changes.
  // Tracked via a state-based previous-value sentinel — React's recommended
  // alternative to a useEffect+setState pair for "adjust state when prop changes"
  // (https://react.dev/learn/you-might-not-need-an-effect).
  const [lastSyncedData, setLastSyncedData] = useState<
    typeof calendars.data | null
  >(null);
  if (calendars.data && calendars.data !== lastSyncedData) {
    setLastSyncedData(calendars.data);
    setPendingSelections(
      new Set(calendars.data.filter((c) => c.selected).map((c) => c.id)),
    );
  }

  const serverSelectedIds = useMemo(() => {
    return new Set(
      (calendars.data ?? []).filter((c) => c.selected).map((c) => c.id),
    );
  }, [calendars.data]);

  const hasPendingChanges = useMemo(() => {
    if (!calendars.data) return false;
    if (pendingSelections.size !== serverSelectedIds.size) return true;
    for (const id of pendingSelections) {
      if (!serverSelectedIds.has(id)) return true;
    }
    return false;
  }, [pendingSelections, serverSelectedIds, calendars.data]);

  const showToast = (next: PanelToast) => {
    toast({
      message: next.text,
      tone: next.kind === "error" ? "danger" : "info",
      actionLabel: next.kind === "undo" ? "Reconnect" : undefined,
      onAction: next.kind === "undo" ? () => void handleReconnect() : undefined,
    });
  };

  const saveMut = useMutation({
    mutationFn: () => saveCalendarSelection([...pendingSelections]),
    onSuccess: () => {
      showToast({ kind: "success", text: "Calendar selection saved." });
    },
    onError: () => {
      showToast({
        kind: "error",
        text: "Couldn't save selection. Your changes are still local — try again.",
      });
    },
  });

  const disconnectMut = useMutation({
    mutationFn: disconnectGCal,
    onSuccess: () => {
      showToast({ kind: "undo", text: "Disconnected from Google." });
    },
    onError: () => {
      showToast({
        kind: "error",
        text: "Couldn't disconnect. Please try again.",
      });
    },
  });

  const togglePending = (id: string) => {
    setPendingSelections((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleConnectClick = async () => {
    setRedirecting(true);
    try {
      const url = await getConnectAuthUrl();
      // eslint-disable-next-line react-hooks/immutability -- full-page OAuth redirect
      window.location.href = url;
    } catch {
      setRedirecting(false);
      showToast({
        kind: "error",
        text: "Couldn't start Google sign-in. Please try again.",
      });
    }
  };

  const handleReconnect = async () => {
    try {
      const url = await getConnectAuthUrl();
      // eslint-disable-next-line react-hooks/immutability -- full-page OAuth redirect
      window.location.href = url;
    } catch {
      showToast({
        kind: "error",
        text: "Couldn't start Google sign-in. Please try again.",
      });
    }
  };

  const isConnected =
    connection.data?.status === "active" ||
    connection.data?.status === "reauth_required";

  return (
    <Card as="section" padding="lg" aria-labelledby="gcal-heading">
      <SectionLabel>Calendar</SectionLabel>
      <Heading id="gcal-heading" variant="section" className="mt-1">
        Google Calendar
      </Heading>

      {connection.isLoading ? (
        <LoadingText className="mt-3" />
      ) : !isConnected ? (
        <>
          <Text variant="muted" as="p" className="mt-1">
            Connect your Google account so Jarvis can read your meetings and
            schedule around them. Read-only access — Jarvis never writes to your
            calendar.
          </Text>
          <Button
            className="mt-4"
            loading={redirecting}
            onClick={() => {
              void handleConnectClick();
            }}
          >
            Connect Google Calendar
          </Button>
        </>
      ) : (
        <ConnectedContent
          reauth={connection.data?.status === "reauth_required"}
          email={connection.data?.email ?? null}
          connectedAt={connection.data?.connected_at ?? null}
          calendars={calendars.data ?? []}
          calendarsLoading={calendars.isLoading}
          pendingSelections={pendingSelections}
          onToggle={togglePending}
          onSave={() => saveMut.mutate()}
          saving={saveMut.isPending}
          hasPendingChanges={hasPendingChanges}
          onDisconnect={() => disconnectMut.mutate()}
          disconnecting={disconnectMut.isPending}
        />
      )}
    </Card>
  );
}

interface ConnectedContentProps {
  reauth: boolean;
  email: string | null;
  connectedAt: string | null;
  calendars: GCalCalendar[];
  calendarsLoading: boolean;
  pendingSelections: Set<string>;
  onToggle: (id: string) => void;
  onSave: () => void;
  saving: boolean;
  hasPendingChanges: boolean;
  onDisconnect: () => void;
  disconnecting: boolean;
}

/**
 * The connected surface, shared by the active and reauth-required states: the
 * reauth state dims and locks the calendar list and disables Save, but keeps
 * the same reading order.
 */
function ConnectedContent(props: ConnectedContentProps) {
  return (
    <>
      {props.reauth ? (
        <div className="mt-3">
          <GCalReauthBanner variant="inline" />
        </div>
      ) : null}

      <ConnectedHeader email={props.email} connectedAt={props.connectedAt} />

      <Text as="h3" variant="body-strong" className="mt-4 mb-2">
        Your calendars
      </Text>
      <div
        className={props.reauth ? "opacity-60 pointer-events-none" : undefined}
      >
        <CalendarList
          calendars={props.calendars}
          loading={props.calendarsLoading}
          pendingSelections={props.pendingSelections}
          onToggle={props.onToggle}
        />
      </div>

      <div className="mt-4 flex gap-2">
        <Button
          size="sm"
          loading={props.saving}
          disabled={!props.hasPendingChanges || props.reauth}
          onClick={props.onSave}
        >
          Save
        </Button>
        <Button
          variant="ghost"
          size="sm"
          disabled={props.disconnecting}
          aria-label="Disconnect Google Calendar"
          onClick={props.onDisconnect}
        >
          {props.disconnecting ? "Disconnecting…" : "Disconnect"}
        </Button>
      </div>
    </>
  );
}

interface ConnectedHeaderProps {
  email: string | null;
  connectedAt: string | null;
}

function ConnectedHeader({ email, connectedAt }: ConnectedHeaderProps) {
  return (
    <Text as="p" variant="muted" className="mt-1">
      <span>Connected as </span>
      <Text as="span" variant="body-strong">
        {email ?? "—"}
      </Text>
      <span> · Connected {formatRelative(connectedAt)}</span>
    </Text>
  );
}

interface CalendarListProps {
  calendars: GCalCalendar[];
  loading: boolean;
  pendingSelections: Set<string>;
  onToggle: (id: string) => void;
}

function CalendarList({
  calendars,
  loading,
  pendingSelections,
  onToggle,
}: CalendarListProps) {
  if (loading) {
    return <Text variant="muted">Loading calendars…</Text>;
  }
  if (calendars.length === 0) {
    return (
      <Text variant="muted">No calendars found in your Google account.</Text>
    );
  }
  return (
    <div className="max-h-[280px] space-y-1 overflow-y-auto">
      {calendars.map((cal) => (
        <CalendarRow
          key={cal.id}
          calendar={cal}
          checked={pendingSelections.has(cal.id)}
          onToggle={onToggle}
        />
      ))}
    </div>
  );
}

interface CalendarRowProps {
  calendar: GCalCalendar;
  checked: boolean;
  onToggle: (id: string) => void;
}

function CalendarRow({ calendar, checked, onToggle }: CalendarRowProps) {
  return (
    <div className="flex items-center gap-2 rounded-md border border-border-subtle px-3 py-2 hover:bg-bg-chip">
      <div
        className="h-3 w-3 shrink-0 rounded-sm"
        style={{ backgroundColor: calendar.background_color || "#e5e7eb" }}
        aria-hidden="true"
      />
      <Text as="span" variant="body" className="min-w-0 flex-1 truncate">
        {calendar.summary}
      </Text>
      {!calendar.is_primary && (
        <Chip variant="outline" size="sm">
          {accessRoleLabel(calendar.access_role)}
        </Chip>
      )}
      <Toggle
        checked={checked}
        onChange={() => onToggle(calendar.id)}
        label={`Toggle calendar ${calendar.summary}`}
      />
    </div>
  );
}
