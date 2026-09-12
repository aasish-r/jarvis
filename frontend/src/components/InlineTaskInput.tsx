import { useEffect, useRef, useState } from "react";
import { createTask, parseTask } from "../api/tasks";
import type { ParsedTaskResponse } from "../types/tasks";

interface Props {
  scheduledDate?: string;
  onCreated: () => void;
}

export function InlineTaskInput({ scheduledDate, onCreated }: Props) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [preview, setPreview] = useState<ParsedTaskResponse | null>(null);
  const [parsing, setParsing] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  async function handleParse() {
    if (!text.trim()) return;
    setParsing(true);
    try {
      const parsed = await parseTask(text);
      setPreview(parsed);
    } finally {
      setParsing(false);
    }
  }

  async function handleConfirm() {
    if (!preview) return;
    await createTask({
      title: preview.title,
      description: preview.description ?? undefined,
      priority: preview.priority,
      due_date: preview.due_date ?? undefined,
      goal_id: preview.goal_id ?? undefined,
      estimated_minutes: preview.estimated_minutes ?? undefined,
      effort_level: preview.effort_level ?? undefined,
      effort_category: preview.effort_category ?? undefined,
      scheduled_date: scheduledDate ?? preview.scheduled_date ?? undefined,
      scheduled_time: preview.scheduled_time ?? undefined,
    });
    setText("");
    setPreview(null);
    setOpen(false);
    onCreated();
  }

  function handleCancel() {
    setText("");
    setPreview(null);
    setOpen(false);
  }

  // Document-level Escape: works even when focus has drifted off the input.
  useEffect(() => {
    if (!open) return;
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") handleCancel();
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [open]);

  // Guarded outside-click: if a preview is set, the user already spent an LLM
  // call — do not discard that work on an accidental click. Escape and ✕ still
  // dismiss unconditionally.
  useEffect(() => {
    if (!open) return;
    function handleMouseDown(e: MouseEvent) {
      if (preview) return;
      if (
        containerRef.current &&
        !containerRef.current.contains(e.target as Node)
      ) {
        handleCancel();
      }
    }
    document.addEventListener("mousedown", handleMouseDown);
    return () => document.removeEventListener("mousedown", handleMouseDown);
  }, [open, preview]);

  if (!open) {
    return (
      <button
        onClick={() => setOpen(true)}
        className="text-xs text-text-dim hover:text-text-primary py-2 px-4 rounded-lg hover:bg-bg-card transition-colors"
      >
        + Add a task{scheduledDate ? " for this day" : ""}
      </button>
    );
  }

  return (
    <div ref={containerRef} className="space-y-2">
      <div className="flex gap-2 items-stretch">
        <input
          autoFocus
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") handleParse();
          }}
          placeholder="Type naturally: call amma tomorrow ~15m"
          className="flex-1 border border-dashed border-border-focus rounded px-2 py-1.5 text-body-sm bg-bg-edit focus:outline-none"
        />
        {!preview && (
          <button
            type="button"
            onClick={handleParse}
            disabled={!text.trim() || parsing}
            aria-label="Parse task"
            className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs font-medium disabled:opacity-50"
          >
            ✓
          </button>
        )}
        <button
          type="button"
          onClick={handleCancel}
          aria-label="Close"
          className="border border-border-default text-text-muted px-3 py-1 rounded text-xs"
        >
          ✕
        </button>
      </div>

      {parsing && <p className="text-xs text-text-dim italic">Parsing…</p>}

      {preview && (
        <div className="bg-bg-card border border-border-default rounded-lg p-3 space-y-2">
          <p className="text-body-sm text-text-primary font-medium">
            {preview.title}
          </p>
          <div className="flex flex-wrap gap-1.5 text-micro">
            <span className="px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
              P{preview.priority}
            </span>
            {preview.estimated_minutes && (
              <span className="px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
                ~{preview.estimated_minutes}m
              </span>
            )}
            {preview.effort_level && (
              <span className="px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
                {preview.effort_level} · {preview.effort_category}
              </span>
            )}
            {preview.due_date && (
              <span className="px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
                due {preview.due_date}
              </span>
            )}
          </div>
          {preview.ai_reasoning && (
            <p className="text-label text-text-dim italic">
              {preview.ai_reasoning}
            </p>
          )}
          <div className="flex gap-2">
            <button
              onClick={handleConfirm}
              className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs font-medium"
            >
              Confirm
            </button>
            <button
              onClick={handleCancel}
              className="border border-border-default text-text-muted px-3 py-1 rounded text-xs"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
