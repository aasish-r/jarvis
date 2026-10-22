import { useEffect, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import { useToast } from "../ui";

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

/**
 * Reads the OAuth callback query params and raises a single notice through the
 * app-wide toast manager (no self-rendered surface). Clears the params so a
 * refresh does not re-fire.
 */
export function OAuthCallbackToast() {
  const [searchParams, setSearchParams] = useSearchParams();
  const toast = useToast();
  const latchedKey = useRef("");

  const gcalParam = searchParams.get("gcal");
  const reasonParam = searchParams.get("reason");
  const incomingKey = gcalParam ? `${gcalParam}|${reasonParam ?? ""}` : "";

  useEffect(() => {
    if (!incomingKey || incomingKey === latchedKey.current) return;
    latchedKey.current = incomingKey;

    const next = resolveToast(gcalParam, reasonParam);
    if (next) {
      toast({
        message: next.text,
        tone: next.kind === "success" ? "info" : "danger",
      });
    }

    // Clear the URL param so refresh doesn't re-fire.
    const params = new URLSearchParams(searchParams);
    params.delete("gcal");
    params.delete("reason");
    setSearchParams(params, { replace: true });
  }, [
    incomingKey,
    gcalParam,
    reasonParam,
    searchParams,
    setSearchParams,
    toast,
  ]);

  return null;
}
