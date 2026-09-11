import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";

type ToastKind = "success" | "error";

interface ToastState {
  kind: ToastKind;
  text: string;
}

const ERROR_REASON_COPY: Record<string, string> = {
  user_cancelled: "Connect cancelled. You can try again any time.",
  exchange_failed: "Couldn't connect to Google. Please try again.",
  invalid_state: "Connection request expired. Please try again.",
};

const ERROR_FALLBACK = "Couldn't connect to Google. Please try again.";

function resolveToast(
  gcal: string | null,
  reason: string | null,
): ToastState | null {
  if (gcal === "connected") {
    return { kind: "success", text: "Connected to Google Calendar." };
  }
  if (gcal === "error") {
    if (reason && ERROR_REASON_COPY[reason]) {
      return { kind: "error", text: ERROR_REASON_COPY[reason] };
    }
    return { kind: "error", text: ERROR_FALLBACK };
  }
  return null;
}

export function OAuthCallbackToast() {
  const [searchParams, setSearchParams] = useSearchParams();
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Snapshot the current ?gcal/?reason into local toast state. We use the
  // "store derived state" pattern: state-based prev-tracking lets us latch
  // the toast once and survive the URL-clearing effect that fires below.
  const gcalParam = searchParams.get("gcal");
  const reasonParam = searchParams.get("reason");
  const incomingKey = gcalParam ? `${gcalParam}|${reasonParam ?? ""}` : "";

  const [latchedKey, setLatchedKey] = useState("");
  const [toast, setToast] = useState<ToastState | null>(null);

  if (incomingKey && incomingKey !== latchedKey) {
    setLatchedKey(incomingKey);
    setToast(resolveToast(gcalParam, reasonParam));
  }

  // Auto-dismiss + URL param cleanup, scheduled once per latched key.
  useEffect(() => {
    if (!toast) return;
    const dismissMs = toast.kind === "success" ? 4000 : 8000;
    timerRef.current = setTimeout(() => setToast(null), dismissMs);

    // Clear the URL param so refresh doesn't re-fire
    const params = new URLSearchParams(searchParams);
    params.delete("gcal");
    params.delete("reason");
    setSearchParams(params, { replace: true });

    return () => {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [latchedKey]);

  if (!toast) return null;

  const handleDismiss = () => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setToast(null);
  };

  const isSuccess = toast.kind === "success";
  const role = isSuccess ? "status" : "alert";
  const ariaLive = isSuccess ? "polite" : "assertive";
  const icon = isSuccess ? "✓" : "⚠";
  const iconClass = isSuccess ? "text-text-muted" : "text-accent-red";

  return (
    <div
      role={role}
      aria-live={ariaLive}
      onClick={handleDismiss}
      className="fixed top-4 right-4 z-50 flex items-center gap-3 bg-bg-card border border-border-default rounded-md shadow-floating px-4 py-3 max-w-[360px] cursor-pointer"
    >
      <span className={`text-sm ${iconClass}`} aria-hidden="true">
        {icon}
      </span>
      <p className="text-xs text-text-primary">{toast.text}</p>
    </div>
  );
}
