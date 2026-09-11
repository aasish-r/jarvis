import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { cn } from "./cn";
import { ToastContext, type ShowToast, type ToastTone } from "./useToast";

interface ToastState {
  message: ReactNode;
  tone: ToastTone;
  duration: number;
  actionLabel?: string;
  onAction?: () => void;
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<ToastState | null>(null);
  const timer = useRef<number | null>(null);

  const clearTimer = useCallback(() => {
    if (timer.current !== null) {
      window.clearTimeout(timer.current);
      timer.current = null;
    }
  }, []);

  const show = useCallback<ShowToast>(
    ({ message, tone = "info", duration, actionLabel, onAction }) => {
      clearTimer();
      // Spec §7.3: no stacking. A repeat call replaces the notice and resets
      // its timer instead of adding a second surface.
      const ms = duration ?? (tone === "danger" ? 8000 : 4000);
      setToast({ message, tone, duration: ms, actionLabel, onAction });
      timer.current = window.setTimeout(() => setToast(null), ms);
    },
    [clearTimer],
  );

  useEffect(() => clearTimer, [clearTimer]);

  return (
    <ToastContext.Provider value={show}>
      {children}
      {toast
        ? createPortal(
            <div
              role={toast.tone === "danger" ? "alert" : "status"}
              aria-live={toast.tone === "danger" ? "assertive" : "polite"}
              className="fixed right-4 top-4 z-50 flex max-w-[360px] items-center gap-3 rounded-md border border-border-default bg-bg-card px-4 py-3 shadow-floating"
            >
              <span
                className={cn(
                  "h-2 w-2 shrink-0 rounded-full",
                  toast.tone === "danger" ? "bg-accent-red" : "bg-accent-gold",
                )}
              />
              <div className="min-w-0 flex-1 text-body-sm text-text-primary">
                {toast.message}
              </div>
              {toast.actionLabel && toast.onAction ? (
                <button
                  type="button"
                  className="text-xs text-accent-gold hover:underline"
                  onClick={() => {
                    clearTimer();
                    setToast(null);
                    toast.onAction?.();
                  }}
                >
                  {toast.actionLabel}
                </button>
              ) : null}
              <button
                type="button"
                aria-label="Dismiss"
                className="text-text-dim transition-colors hover:text-text-primary"
                onClick={() => {
                  clearTimer();
                  setToast(null);
                }}
              >
                ✕
              </button>
            </div>,
            document.body,
          )
        : null}
    </ToastContext.Provider>
  );
}
