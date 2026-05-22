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

function resolveToast(gcal: string | null, reason: string | null): ToastState | null {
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
  const [toast, setToast] = useState<ToastState | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const handledRef = useRef(false);

  useEffect(() => {
    if (handledRef.current) return;
    const gcal = searchParams.get("gcal");
    if (!gcal) return;
    const reason = searchParams.get("reason");
    const next = resolveToast(gcal, reason);
    if (!next) return;
    handledRef.current = true;
    setToast(next);
    const dismissMs = next.kind === "success" ? 4000 : 8000;
    timerRef.current = setTimeout(() => {
      setToast(null);
    }, dismissMs);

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
  }, [searchParams, setSearchParams]);

  const handleDismiss = () => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setToast(null);
  };

  if (!toast) return null;

  const isSuccess = toast.kind === "success";
  const role = isSuccess ? "status" : "alert";
  const ariaLive = isSuccess ? "polite" : "assertive";
  const icon = isSuccess ? "✓" : "⚠";
  const iconClass = isSuccess ? "text-green-600" : "text-red-700";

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
