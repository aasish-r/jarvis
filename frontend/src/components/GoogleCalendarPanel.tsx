import { useMemo, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  disconnectGCal,
  getConnectAuthUrl,
  saveCalendarSelection,
  type GCalAccessRole,
  type GCalCalendar,
} from "../api/gcal";
import { useGCalConnection } from "../hooks/useGCalConnection";
import { useGCalCalendars } from "../hooks/useGCalCalendars";
import { GCalReauthBanner } from "./GCalReauthBanner";

function formatRelative(iso: string | null): string {
  if (!iso) return "never";
  const ts = new Date(iso).getTime();
  const diff = Date.now() - ts;
  if (diff < 60_000) return "just now";
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)}m ago`;
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)}h ago`;
  return new Date(iso).toLocaleDateString();
}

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
  const queryClient = useQueryClient();
  const connection = useGCalConnection();
  const calendars = useGCalCalendars();

  const [pendingSelections, setPendingSelections] = useState<Set<string>>(
    new Set(),
  );
  const [redirecting, setRedirecting] = useState(false);
  const [toast, setToast] = useState<PanelToast | null>(null);
  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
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
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    setToast(next);
    const dismissMs = next.kind === "success" ? 4000 : 8000;
    toastTimerRef.current = setTimeout(() => setToast(null), dismissMs);
  };

  const saveMut = useMutation({
    mutationFn: () => saveCalendarSelection([...pendingSelections]),
    onSuccess: () => {
      showToast({ kind: "success", text: "Calendar selection saved." });
      queryClient.invalidateQueries({ queryKey: ["gcal"] });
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
      queryClient.invalidateQueries({ queryKey: ["gcal"] });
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
      window.location.href = url;
    } catch {
      showToast({
        kind: "error",
        text: "Couldn't start Google sign-in. Please try again.",
      });
    }
  };

  return (
    <section className="border border-border-subtle rounded-lg p-5 mt-6">
      {connection.isLoading ? (
        <LoadingState />
      ) : connection.data?.status === "disconnected" ||
        connection.data?.status === "revoked" ||
        !connection.data ? (
        <DisconnectedState
          onConnect={handleConnectClick}
          redirecting={redirecting}
        />
      ) : connection.data.status === "reauth_required" ? (
        <ReauthState
          email={connection.data.email}
          connectedAt={connection.data.connected_at}
          calendars={calendars.data ?? []}
          calendarsLoading={calendars.isLoading}
          pendingSelections={pendingSelections}
          onToggle={togglePending}
          onDisconnect={() => disconnectMut.mutate()}
          disconnecting={disconnectMut.isPending}
        />
      ) : (
        <ConnectedState
          email={connection.data.email}
          connectedAt={connection.data.connected_at}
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

      {toast && (
        <div
          role={toast.kind === "error" ? "alert" : "status"}
          aria-live={toast.kind === "error" ? "assertive" : "polite"}
          className="fixed top-4 right-4 z-50 flex items-center gap-3 bg-bg-card border border-border-default rounded-md shadow-floating px-4 py-3 max-w-[360px]"
        >
          <p className="text-xs text-text-primary">{toast.text}</p>
          {toast.kind === "undo" && (
            <button
              type="button"
              onClick={handleReconnect}
              className="text-xs font-medium text-text-primary underline hover:text-text-secondary"
            >
              Reconnect
            </button>
          )}
        </div>
      )}
    </section>
  );
}

function LoadingState() {
  return <div className="text-xs text-text-muted py-2">Loading…</div>;
}

interface DisconnectedStateProps {
  onConnect: () => void;
  redirecting: boolean;
}

function DisconnectedState({ onConnect, redirecting }: DisconnectedStateProps) {
  return (
    <>
      <h2 className="font-sans text-sm font-medium text-text-primary mb-2">
        Google Calendar
      </h2>
      <p className="text-xs text-text-secondary mb-4">
        Connect your Google account so Jarvis can read your meetings and
        schedule around them. Read-only access — Jarvis never writes to your
        calendar.
      </p>
      <button
        type="button"
        onClick={onConnect}
        disabled={redirecting}
        className="px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover disabled:opacity-50"
      >
        {redirecting ? "Redirecting…" : "Connect Google Calendar"}
      </button>
    </>
  );
}

interface ConnectedStateProps {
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

function ConnectedState(props: ConnectedStateProps) {
  return (
    <>
      <h2 className="font-sans text-sm font-medium text-text-primary mb-2">
        Google Calendar
      </h2>
      <ConnectedHeader email={props.email} connectedAt={props.connectedAt} />

      <h3 className="text-xs font-medium text-text-primary mb-2">
        Your calendars
      </h3>
      <CalendarList
        calendars={props.calendars}
        loading={props.calendarsLoading}
        pendingSelections={props.pendingSelections}
        onToggle={props.onToggle}
      />

      <div className="flex gap-2 mt-4">
        <button
          type="button"
          onClick={props.onSave}
          disabled={!props.hasPendingChanges || props.saving}
          className="px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover disabled:opacity-50"
        >
          {props.saving ? "Saving…" : "Save"}
        </button>
        <button
          type="button"
          onClick={props.onDisconnect}
          disabled={props.disconnecting}
          aria-label="Disconnect Google Calendar"
          className="px-3 py-1.5 border border-border-default text-text-muted text-xs rounded-md hover:bg-bg-chip disabled:opacity-50"
        >
          {props.disconnecting ? "Disconnecting…" : "Disconnect"}
        </button>
      </div>
    </>
  );
}

interface ReauthStateProps {
  email: string | null;
  connectedAt: string | null;
  calendars: GCalCalendar[];
  calendarsLoading: boolean;
  pendingSelections: Set<string>;
  onToggle: (id: string) => void;
  onDisconnect: () => void;
  disconnecting: boolean;
}

function ReauthState(props: ReauthStateProps) {
  return (
    <>
      <div className="mb-4">
        <GCalReauthBanner variant="inline" />
      </div>
      <h2 className="font-sans text-sm font-medium text-text-primary mb-2">
        Google Calendar
      </h2>
      <ConnectedHeader email={props.email} connectedAt={props.connectedAt} />

      <h3 className="text-xs font-medium text-text-primary mb-2">
        Your calendars
      </h3>
      <div className="opacity-60 pointer-events-none">
        <CalendarList
          calendars={props.calendars}
          loading={props.calendarsLoading}
          pendingSelections={props.pendingSelections}
          onToggle={props.onToggle}
        />
      </div>

      <div className="flex gap-2 mt-4">
        <button
          type="button"
          disabled
          className="px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md disabled:opacity-50"
        >
          Save
        </button>
        <button
          type="button"
          onClick={props.onDisconnect}
          disabled={props.disconnecting}
          aria-label="Disconnect Google Calendar"
          className="px-3 py-1.5 border border-border-default text-text-muted text-xs rounded-md hover:bg-bg-chip disabled:opacity-50"
        >
          {props.disconnecting ? "Disconnecting…" : "Disconnect"}
        </button>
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
    <p className="text-xs text-text-secondary mb-4">
      <span className="text-text-muted">Connected as </span>
      <span className="text-text-primary font-medium">{email ?? "—"}</span>
      <span className="text-text-muted">
        {" "}
        · Connected {formatRelative(connectedAt)}
      </span>
    </p>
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
    return <div className="text-xs text-text-muted">Loading calendars…</div>;
  }
  if (calendars.length === 0) {
    return (
      <div className="text-xs text-text-muted">
        No calendars found in your Google account.
      </div>
    );
  }
  return (
    <div className="max-h-[280px] overflow-y-auto space-y-1">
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
    <label className="flex items-center gap-2 py-2 px-3 border border-border-subtle rounded-md hover:bg-bg-chip cursor-pointer">
      <input
        type="checkbox"
        className="w-4 h-4 cursor-pointer"
        checked={checked}
        onChange={() => onToggle(calendar.id)}
        aria-label={`Toggle calendar ${calendar.summary}`}
      />
      <div
        className="w-3 h-3 rounded-sm flex-shrink-0"
        style={{ backgroundColor: calendar.background_color || "#e5e7eb" }}
        aria-hidden="true"
      />
      <span className="text-xs text-text-primary flex-1 truncate">
        {calendar.summary}
      </span>
      {!calendar.is_primary && (
        <span className="text-[10px] uppercase tracking-wide text-text-dim">
          {accessRoleLabel(calendar.access_role)}
        </span>
      )}
    </label>
  );
}
