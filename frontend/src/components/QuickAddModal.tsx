import { useEffect, useRef, useState } from "react";
import { createTask, parseTask } from "../api/tasks";
import type { ParsedTask } from "../types/api";

const PRIORITIES = [1, 2, 3, 4, 5] as const;
const EFFORT_LEVELS = ["light", "medium", "heavy"] as const;
const EFFORT_CATEGORIES = [
  "deep_work",
  "errand",
  "admin",
  "creative",
  "social",
  "exercise",
] as const;

const pillBase =
  "px-2 py-0.5 rounded-lg text-[10px] cursor-pointer select-none transition-colors";
const pillIdle = `${pillBase} bg-bg-chip text-text-muted hover:bg-border-subtle`;
const pillActive = `${pillBase} bg-accent-gold-pale text-text-primary ring-1 ring-accent-gold`;

function CyclePill<T extends string | number>({
  value,
  options,
  format,
  onChange,
}: {
  value: T;
  options: readonly T[];
  format: (v: T) => string;
  onChange: (v: T) => void;
}) {
  const idx = options.indexOf(value);
  return (
    <button
      type="button"
      onClick={() => onChange(options[(idx + 1) % options.length])}
      className={pillIdle}
      title="Click to cycle"
    >
      {format(value)}
    </button>
  );
}

function SelectPill<T extends string>({
  value,
  options,
  format,
  onChange,
}: {
  value: T | null;
  options: readonly T[];
  format: (v: T) => string;
  onChange: (v: T) => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function close(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node))
        setOpen(false);
    }
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className={open ? pillActive : pillIdle}
      >
        {value ? format(value) : "—"}
      </button>
      {open && (
        <div className="absolute top-full left-0 mt-1 bg-bg-card border border-border-default rounded-lg shadow-floating z-10 py-1 min-w-[120px]">
          {options.map((opt) => (
            <button
              key={opt}
              type="button"
              onClick={() => {
                onChange(opt);
                setOpen(false);
              }}
              className={`block w-full text-left px-3 py-1.5 text-[11px] hover:bg-bg-chip ${
                opt === value
                  ? "text-text-primary font-medium"
                  : "text-text-muted"
              }`}
            >
              {format(opt)}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function EstimatePill({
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

interface Props {
  onClose: () => void;
  onCreated: () => void;
}

export function QuickAddModal({ onClose, onCreated }: Props) {
  const [text, setText] = useState("");
  const [preview, setPreview] = useState<ParsedTask | null>(null);
  const [parsing, setParsing] = useState(false);
  const [scheduleDate, setScheduleDate] = useState("");
  const [scheduleTime, setScheduleTime] = useState("");
  const [priority, setPriority] = useState(3);
  const [estimate, setEstimate] = useState<number | null>(null);
  const [effortLevel, setEffortLevel] = useState<string | null>(null);
  const [effortCategory, setEffortCategory] = useState<string | null>(null);
  const [dueDate, setDueDate] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [onClose]);

  async function handleParse() {
    if (!text.trim()) return;
    setParsing(true);
    try {
      const parsed = await parseTask(text);
      setPreview(parsed);
      setPriority(parsed.priority);
      setEstimate(parsed.estimated_minutes);
      setEffortLevel(parsed.effort_level);
      setEffortCategory(parsed.effort_category);
      setDueDate(parsed.due_date ?? "");
      if (parsed.scheduled_date) setScheduleDate(parsed.scheduled_date);
      if (parsed.scheduled_time) setScheduleTime(parsed.scheduled_time);
    } finally {
      setParsing(false);
    }
  }

  async function handleConfirm() {
    if (!preview) return;
    await createTask({
      title: preview.title,
      description: preview.description ?? undefined,
      priority,
      due_date: dueDate || undefined,
      goal_id: preview.goal_id ?? undefined,
      estimated_minutes: estimate ?? undefined,
      effort_level: effortLevel ?? undefined,
      effort_category: effortCategory ?? undefined,
      scheduled_date: scheduleDate || undefined,
      scheduled_time: scheduleTime || undefined,
    });
    onCreated();
  }

  const formatCategory = (v: string) => v.replace(/_/g, " ");

  return (
    <div
      className="fixed inset-0 bg-black/20 flex items-center justify-center z-50"
      onClick={onClose}
    >
      <div
        className="bg-bg-card border border-border-default rounded-lg w-[480px] shadow-lg"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex justify-between items-center p-5 border-b border-border-subtle">
          <h2 className="font-serif text-lg font-normal">Add Task</h2>
          <button
            onClick={onClose}
            className="text-text-dim hover:text-text-primary text-lg"
          >
            ✕
          </button>
        </div>

        <div className="p-5 space-y-4">
          <div className="flex gap-2 items-stretch">
            <input
              ref={inputRef}
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                if (preview) setPreview(null);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !preview) handleParse();
                if (e.key === "Enter" && preview) handleConfirm();
              }}
              placeholder='Type naturally: "call amma tomorrow ~15m"'
              className="flex-1 border border-border-default rounded px-3 py-2 text-[13px] bg-bg-page focus:outline-none focus:border-border-focus"
            />
            {!preview && (
              <button
                type="button"
                onClick={handleParse}
                disabled={!text.trim() || parsing}
                className="bg-text-primary text-bg-page px-4 py-2 rounded text-xs font-medium disabled:opacity-50"
              >
                {parsing ? "Parsing…" : "Parse"}
              </button>
            )}
          </div>

          {preview && (
            <div className="bg-bg-page border border-border-subtle rounded-lg p-4 space-y-3">
              <p className="text-[14px] text-text-primary font-medium">
                {preview.title}
              </p>

              {preview.description && (
                <p className="text-[12px] text-text-muted">
                  {preview.description}
                </p>
              )}

              <div className="flex flex-wrap gap-1.5 items-center">
                <CyclePill
                  value={priority}
                  options={PRIORITIES}
                  format={(v) => `P${v}`}
                  onChange={setPriority}
                />
                <EstimatePill value={estimate} onChange={setEstimate} />
                <SelectPill
                  value={effortLevel as (typeof EFFORT_LEVELS)[number] | null}
                  options={EFFORT_LEVELS}
                  format={(v) => v}
                  onChange={setEffortLevel}
                />
                <SelectPill
                  value={
                    effortCategory as (typeof EFFORT_CATEGORIES)[number] | null
                  }
                  options={EFFORT_CATEGORIES}
                  format={formatCategory}
                  onChange={setEffortCategory}
                />
                <div className="relative">
                  <input
                    type="date"
                    value={dueDate}
                    onChange={(e) => setDueDate(e.target.value)}
                    className={`${pillBase} bg-bg-chip text-text-muted w-[110px] border-none outline-none`}
                    title="Due date"
                  />
                </div>
              </div>

              {preview.ai_reasoning && (
                <p className="text-[11px] text-text-dim italic">
                  {preview.ai_reasoning}
                </p>
              )}

              <div className="border-t border-border-subtle pt-3 space-y-2">
                <p className="text-[10px] uppercase tracking-wider text-text-dim">
                  Schedule (optional)
                </p>
                <div className="flex gap-2">
                  <input
                    type="date"
                    value={scheduleDate}
                    onChange={(e) => setScheduleDate(e.target.value)}
                    className="flex-1 border border-border-default rounded px-2 py-1.5 text-xs bg-bg-page"
                  />
                  <input
                    type="time"
                    value={scheduleTime}
                    onChange={(e) => setScheduleTime(e.target.value)}
                    className="w-[120px] border border-border-default rounded px-2 py-1.5 text-xs bg-bg-page"
                  />
                </div>
              </div>

              <div className="flex gap-2 pt-1">
                <button
                  onClick={handleConfirm}
                  className="bg-text-primary text-bg-page px-4 py-2 rounded text-xs font-medium"
                >
                  {scheduleDate ? "Add & Schedule" : "Add to Backlog"}
                </button>
                <button
                  onClick={() => {
                    setPreview(null);
                    setScheduleDate("");
                    setScheduleTime("");
                  }}
                  className="border border-border-default text-text-muted px-4 py-2 rounded text-xs"
                >
                  Re-edit
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
