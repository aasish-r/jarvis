import { getConnectAuthUrl } from "../api/gcal";
import { useGCalConnection } from "../hooks/useGCalConnection";

interface GCalReauthBannerProps {
  variant?: "default" | "inline";
}

export function GCalReauthBanner({
  variant = "default",
}: GCalReauthBannerProps) {
  const connection = useGCalConnection();

  if (connection.data?.status !== "reauth_required") {
    return null;
  }

  const padding = variant === "inline" ? "p-3" : "p-4";

  const handleReconnect = async () => {
    try {
      const url = await getConnectAuthUrl();
      window.location.href = url;
    } catch {
      // Fail silently — banner is the user's only path; failed fetch is rare and
      // a refresh recovers. Toast surface lives in GoogleCalendarPanel only.
    }
  };

  return (
    <div
      role="alert"
      aria-live="polite"
      className={`flex items-start gap-4 ${padding} bg-bg-card border border-border-default border-l-4 border-l-accent-umber rounded-md`}
    >
      <div className="flex-1">
        <h3 className="text-body-sm font-medium text-text-primary mb-1">
          Reconnect Google Calendar
        </h3>
        <p className="text-xs text-text-secondary leading-snug">
          Your authorization expired. Jarvis isn't reading your meetings.
        </p>
      </div>
      <button
        type="button"
        onClick={handleReconnect}
        className="flex-shrink-0 px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover"
      >
        Reconnect
      </button>
    </div>
  );
}
