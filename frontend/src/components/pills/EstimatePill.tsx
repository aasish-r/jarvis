import { useEffect, useRef, useState } from "react";
import { pillIdle } from "./pillTokens";

export function EstimatePill({
  value,
  onChange,
}: {
  value: number | null;
  onChange: (v: number | null) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(String(value ?? ""));
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (editing) inputRef.current?.focus();
  }, [editing]);

  function commit() {
    const n = parseInt(draft, 10);
    onChange(n > 0 ? n : null);
    setEditing(false);
  }

  if (editing) {
    return (
      <input
        ref={inputRef}
        value={draft}
        onChange={(e) => setDraft(e.target.value.replace(/\D/g, ""))}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") commit();
          if (e.key === "Escape") setEditing(false);
        }}
        className="w-[60px] px-2 py-0.5 rounded-lg text-[10px] border border-border-focus bg-bg-page text-text-primary outline-none"
        placeholder="min"
      />
    );
  }

  return (
    <button
      type="button"
      onClick={() => {
        setDraft(String(value ?? ""));
        setEditing(true);
      }}
      className={pillIdle}
    >
      {value ? `~${value}m` : "+ time"}
    </button>
  );
}
