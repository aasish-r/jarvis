import { useEffect, useRef } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import { useConversationSpine } from "./useConversationSpine";

/**
 * Turns a focus-check-in notification tap into a Conversation starter. The
 * notification deep-links to `/?slot_id=…&action=checkin`; this seeds the
 * assistant turn that renders `planner.sessionResolution`, then drops the query
 * so a reload doesn't re-seed. Only the home route participates — the Planner
 * still owns snooze/cancel actions.
 */
export function SessionResolutionStarter() {
  const { startSessionResolution } = useConversationSpine();
  const location = useLocation();
  const [searchParams, setSearchParams] = useSearchParams();
  const handled = useRef<string | null>(null);
  const slotId = searchParams.get("slot_id");
  const action = searchParams.get("action");

  useEffect(() => {
    if (location.pathname !== "/" || !slotId || action !== "checkin") {
      handled.current = null;
      return;
    }
    const key = `${slotId}:checkin`;
    if (handled.current === key) return;
    handled.current = key;
    void startSessionResolution(slotId)
      .catch(() => undefined)
      .finally(() => {
        const next = new URLSearchParams(searchParams);
        next.delete("action");
        next.delete("slot_id");
        setSearchParams(next, { replace: true });
      });
  }, [
    action,
    location.pathname,
    slotId,
    startSessionResolution,
    searchParams,
    setSearchParams,
  ]);

  return null;
}
