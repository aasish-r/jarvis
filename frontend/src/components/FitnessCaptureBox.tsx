import { useState } from "react";

interface Props {
  onSubmit: (text: string) => void;
  isLoading: boolean;
}

export function FitnessCaptureBox({ onSubmit, isLoading }: Props) {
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
      <div className="flex justify-end mt-2">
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
