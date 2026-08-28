import { useEffect, useRef, useState } from "react";
import type { Suggestion } from "../types/api";
import { HealthSuggestionCard } from "./HealthSuggestionCard";
import { SuggestionDetails } from "./BellCard";

interface Props {
  suggestion: Suggestion;
  onClose: () => void;
  onApprove: () => Promise<void>;
  onDismiss: () => Promise<void>;
  onEdit: (bodyText: string) => Promise<void>;
}

export function SuggestionReviewModal({
  suggestion,
  onClose,
  onApprove,
  onDismiss,
  onEdit,
}: Props) {
  const [bodyText, setBodyText] = useState(suggestion.body_text);
  const [saving, setSaving] = useState(false);
  const closeRef = useRef<HTMLButtonElement>(null);
  const dismissRef = useRef<HTMLButtonElement>(null);
  const saveRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    closeRef.current?.focus();
    function handleKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [onClose]);

  async function save() {
    if (!bodyText.trim() || bodyText === suggestion.body_text) return;
    setSaving(true);
    try {
      await onEdit(bodyText.trim());
    } finally {
      setSaving(false);
    }
  }

  const isHealth =
    suggestion.type === "physical_health_issue" ||
    suggestion.type === "mental_health_issue";

  function trapFocus(event: React.KeyboardEvent<HTMLElement>) {
    if (event.key !== "Tab") return;
    if (event.shiftKey && event.currentTarget === closeRef.current) {
      event.preventDefault();
      (saveRef.current?.disabled ? dismissRef.current : saveRef.current)?.focus();
    } else if (
      !event.shiftKey &&
      event.currentTarget === (saveRef.current?.disabled ? dismissRef.current : saveRef.current)
    ) {
      event.preventDefault();
      closeRef.current?.focus();
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/35 px-4"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-label={`Review ${suggestion.type} suggestion`}
        className="w-full max-w-[560px] max-h-[calc(100vh-2rem)] overflow-y-auto rounded-lg border border-border-default bg-bg-card p-5 shadow-lg"
      >
        <div className="mb-4 flex items-start justify-between gap-4">
          <div>
            <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim">
              {suggestion.type}{suggestion.input_source_id ? " · from journal" : ""}
            </p>
            <h2 className="mt-1 font-serif text-[20px] font-normal leading-[1.2] text-text-primary">
              Review suggestion
            </h2>
          </div>
          <button
            ref={closeRef}
            type="button"
            aria-label="Close"
            onClick={onClose}
            onKeyDown={trapFocus}
            className="text-lg leading-none text-text-dim hover:text-text-primary"
          >
            ×
          </button>
        </div>

        {isHealth ? (
          <HealthSuggestionCard suggestion={suggestion} onDismiss={onDismiss} onConfirmed={onClose} />
        ) : (
          <>
            <label className="block text-[11px] text-text-secondary" htmlFor="suggestion-summary">
              What Jarvis understood
            </label>
            <textarea
              id="suggestion-summary"
              value={bodyText}
              onChange={(event) => setBodyText(event.target.value)}
              rows={3}
              className="mt-1 w-full resize-y rounded-md border border-border-default bg-bg-page px-3 py-2 text-sm text-text-primary focus:outline-none focus:border-border-focus"
            />
            <div className="mt-4 rounded-md border border-border-subtle bg-bg-page p-3">
              <SuggestionDetails suggestion={suggestion} />
            </div>
            <div className="mt-5 flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={onApprove}
                className="rounded-md bg-bg-button-primary px-3 py-1.5 text-xs font-medium text-text-oncard-dark hover:bg-bg-button-primary-hover"
              >
                ✓ Approve
              </button>
              <button
                ref={dismissRef}
                type="button"
                onClick={onDismiss}
                onKeyDown={trapFocus}
                className="rounded-md border border-border-default px-3 py-1.5 text-xs text-text-muted hover:bg-bg-chip"
              >
                Dismiss
              </button>
              <button
                ref={saveRef}
                type="button"
                disabled={saving || !bodyText.trim() || bodyText === suggestion.body_text}
                onClick={save}
                onKeyDown={trapFocus}
                className="ml-auto text-xs text-accent-gold hover:underline disabled:cursor-not-allowed disabled:opacity-50"
              >
                {saving ? "Saving…" : "Save changes"}
              </button>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
