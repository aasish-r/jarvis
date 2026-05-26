import { useCallback, useEffect, useRef, useState } from "react";

interface Props {
  onSubmit: (reason: string) => void;
  onSkip: () => void;
}

/**
 * Feedback modal for reject-reason capture.
 * Expects to be mounted only when visible (use conditional rendering in parent).
 * State resets naturally on mount/unmount.
 */
export function FeedbackModal({ onSubmit, onSkip }: Props) {
  const [reason, setReason] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const prefersReducedMotion =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Auto-focus textarea on mount
  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.focus();
    }
  }, []);

  // Escape key handler
  const handleSkip = useCallback(() => onSkip(), [onSkip]);
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        handleSkip();
      }
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [handleSkip]);

  return (
    <div
      className="fixed inset-0 z-30 flex items-center justify-center bg-black/20"
      style={{
        transition: prefersReducedMotion ? "none" : "opacity 200ms ease",
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        className="bg-bg-card rounded-lg p-8 w-[320px]"
        style={{ boxShadow: "var(--shadow-lg)" }}
      >
        <h2 className="text-[14px] font-medium text-text-primary">
          Why did you reject this?
        </h2>
        <p className="text-[11px] text-text-muted mt-1">
          Optional -- helps Jarvis learn
        </p>

        <textarea
          ref={textareaRef}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          className="border border-border-default rounded-md p-2 w-full h-20 mt-4 text-[11px] font-normal resize-none focus:outline-none focus:ring-2 focus:ring-accent-gold focus:ring-offset-2"
          placeholder="e.g. I prefer deep work in the afternoon"
        />

        <div className="mt-4 flex justify-end gap-2">
          <button
            type="button"
            onClick={onSkip}
            className="text-text-muted text-[11px] font-medium hover:text-text-primary transition-colors"
          >
            Skip
          </button>
          <button
            type="button"
            onClick={() => onSubmit(reason)}
            disabled={reason.trim().length === 0}
            className="bg-accent-gold text-white text-[11px] font-medium px-3 py-1.5 rounded-md disabled:opacity-50 disabled:cursor-not-allowed transition-opacity"
          >
            Send Feedback
          </button>
        </div>
      </div>
    </div>
  );
}
