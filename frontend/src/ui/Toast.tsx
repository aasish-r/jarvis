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
              className="fixed bottom-4 left-4 z-50 flex min-h-12 max-w-[360px] items-center gap-2 rounded-lg bg-text-primary pl-4 pr-2 text-text-oncard-dark shadow-floating"
            >
              <span
                className={cn(
                  "h-2 w-2 shrink-0 rounded-full",
                  toast.tone === "danger" ? "bg-accent-red" : "bg-accent-gold",
                )}
              />
              <div className="min-w-0 flex-1 py-2 text-sm">{toast.message}</div>
              {toast.actionLabel && toast.onAction ? (
                <button
                  type="button"
                  className="min-h-11 px-3 text-sm font-semibold text-accent-gold-soft hover:underline"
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
                className="h-11 w-11 text-accent-gold-soft transition-colors hover:text-text-oncard-dark"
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
