import { useState } from "react";

interface Props {
  onSubmit: (text: string) => void;
  isLoading: boolean;
  /** Optional short date label, e.g. "Sun, Sep 20", shown as where the entry will save. */
  dateLabel?: string;
}

export function FitnessCaptureBox({ onSubmit, isLoading, dateLabel }: Props) {
  const [text, setText] = useState("");
  const trimmed = text.trim();
  const disabled = trimmed.length === 0 || isLoading;

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (disabled) return;
        onSubmit(trimmed);
        setText("");
      }}
      className="mb-6"
    >
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={3}
        placeholder="Log a meal, weight, workout — natural language is fine."
        className="w-full px-3 py-2 text-sm border border-border-subtle rounded-md bg-bg-card focus:outline-none focus:border-accent-gold"
      />
      <div className="flex justify-between items-center mt-2">
        {dateLabel ? (
          <span className="text-xs text-text-muted">
            Saving to{" "}
            <span className="text-accent-gold-dark font-medium">
              {dateLabel}
            </span>
          </span>
        ) : (
          <span />
        )}
        <button
          type="submit"
          disabled={disabled}
          className="px-3 py-1.5 text-sm rounded-md bg-accent-gold text-white disabled:opacity-50"
        >
          {isLoading ? "Capture…" : "Capture"}
        </button>
      </div>
    </form>
  );
}
