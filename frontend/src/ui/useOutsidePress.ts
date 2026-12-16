import { useEffect, useLayoutEffect, useRef, type RefObject } from "react";

interface UseOutsidePressOptions {
  /** Elements that count as inside (the panel, its anchor). */
  insideRefs: Array<RefObject<Element | null>>;
  /** Receives the pointerdown that dismissed, so a host can tell what was pressed. */
  onDismiss: (event?: PointerEvent) => void;
  /** Set false while something else (a dialog, a nested popover) owns dismissal. */
  enabled?: boolean;
  /** Also dismiss on Escape. Default true. */
  escape?: boolean;
}

/**
 * Dismiss a floating panel on any press outside it. One behaviour for every
 * popover: it listens for `pointerdown` in the capture phase on `document`, so
 * nothing in the page can swallow it — a handler that stops propagation or
 * calls `preventDefault` on pointerdown (which also suppresses the compat
 * `mousedown`) cannot keep the panel open. A press inside a modal dialog
 * (`aria-modal`) belongs to that dialog, not to the page behind it.
 */
export function useOutsidePress({
  insideRefs,
  onDismiss,
  enabled = true,
  escape = true,
}: UseOutsidePressOptions): void {
  const insideRef = useRef(insideRefs);
  const dismissRef = useRef(onDismiss);
  // Latest props, written after commit so the listener never goes stale.
  useLayoutEffect(() => {
    insideRef.current = insideRefs;
    dismissRef.current = onDismiss;
  });

  useEffect(() => {
    if (!enabled) return;
    function onPointerDown(event: PointerEvent) {
      const target = event.target;
      if (!(target instanceof Node)) return;
      if (insideRef.current.some((ref) => ref.current?.contains(target)))
        return;
      // A modal and its scrim belong to the dialog, not the page behind it.
      if (
        target instanceof Element &&
        target.closest('[aria-modal="true"], [data-overlay-layer]')
      )
        return;
      dismissRef.current(event);
    }
    function onKeyDown(event: KeyboardEvent) {
      if (escape && event.key === "Escape") dismissRef.current();
    }
    document.addEventListener("pointerdown", onPointerDown, true);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown, true);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [enabled, escape]);
}
