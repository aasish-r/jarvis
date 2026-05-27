import { useState, type FormEvent } from "react";
import {
  buildDateTime,
  compareTimes,
  normalizeSlotTitle,
} from "../lib/plannerSlots";
import type {
  PlannerTaskSummary,
  SlotCreateRequest,
} from "../types/api";

type BlockType = SlotCreateRequest["block_type"];

interface Props {
  selectedDate: string;
  startTime: string;
  endTime: string;
  tasks: PlannerTaskSummary[];
  onCreate: (data: SlotCreateRequest) => void;
  onClose: () => void;
}

const BLOCK_TYPES: { value: BlockType; label: string }[] = [
  { value: "focus", label: "Focus" },
  { value: "personal", label: "Personal" },
  { value: "break", label: "Break" },
  { value: "task", label: "Task" },
];

export function ManualSlotPopover({
  selectedDate,
  startTime: initialStartTime,
  endTime: initialEndTime,
  tasks,
  onCreate,
  onClose,
}: Props) {
  const [title, setTitle] = useState("");
  const [startTime, setStartTime] = useState(initialStartTime);
  const [endTime, setEndTime] = useState(initialEndTime);
  const [blockType, setBlockType] = useState<BlockType>("focus");
  const [selectedTaskIds, setSelectedTaskIds] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);

  const selectedTasks = tasks.filter((task) => selectedTaskIds.includes(task.id));
  const effortCategory =
    selectedTasks.find((task) => task.effort_category)?.effort_category ?? null;

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    const normalizedTitle = normalizeSlotTitle(title);
    if (!normalizedTitle) {
      setError("Name this slot before saving.");
      return;
    }
    if (compareTimes(startTime, endTime) >= 0) {
      setError("End time must be after start time.");
      return;
    }

    onCreate({
      title: normalizedTitle,
      block_type: blockType,
      source: "manual",
      starts_at: buildDateTime(selectedDate, startTime),
      ends_at: buildDateTime(selectedDate, endTime),
      task_ids: selectedTaskIds,
      effort_category: effortCategory as SlotCreateRequest["effort_category"],
    });
    onClose();
  };

  return (
    <form
      onSubmit={handleSubmit}
      onClick={(event) => event.stopPropagation()}
      onPointerDown={(event) => event.stopPropagation()}
      className="absolute z-40 rounded-lg border border-border-default bg-bg-card p-3 shadow-lg"
      style={{ top: 0, left: 60, width: 280 }}
      aria-label={`Create slot at ${initialStartTime}`}
    >
      <div className="mb-2 flex items-center justify-between">
        <p className="text-[11px] font-medium text-text-primary">New slot</p>
        <button
          type="button"
          onClick={onClose}
          className="rounded px-1.5 py-0.5 text-[11px] text-text-dim hover:text-text-primary"
          aria-label="Close manual slot form"
        >
          ×
        </button>
      </div>

      <label className="mb-2 block text-[10px] font-medium text-text-muted">
        Slot title
        <input
          value={title}
          onChange={(event) => {
            setTitle(event.target.value);
            setError(null);
          }}
          className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
          placeholder="Deep work, commute, dinner..."
        />
      </label>

      <div className="mb-2 grid grid-cols-2 gap-2">
        <label className="block text-[10px] font-medium text-text-muted">
          Start time
          <input
            type="time"
            value={startTime}
            onChange={(event) => {
              setStartTime(event.target.value);
              setError(null);
            }}
            className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
          />
        </label>
        <label className="block text-[10px] font-medium text-text-muted">
          End time
          <input
            type="time"
            value={endTime}
            onChange={(event) => {
              setEndTime(event.target.value);
              setError(null);
            }}
            className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
          />
        </label>
      </div>

      <div className="mb-2">
        <p className="mb-1 text-[10px] font-medium text-text-muted">Type</p>
        <div className="grid grid-cols-2 gap-1">
          {BLOCK_TYPES.map((type) => (
            <button
              key={type.value}
              type="button"
              onClick={() => setBlockType(type.value)}
              className={`rounded border px-2 py-1 text-[10px] transition-colors ${
                blockType === type.value
                  ? "border-accent-gold bg-accent-gold text-white"
                  : "border-border-default bg-bg-page text-text-primary hover:border-accent-gold-pale"
              }`}
              aria-pressed={blockType === type.value}
            >
              {type.label}
            </button>
          ))}
        </div>
      </div>

      {tasks.length > 0 && (
        <div className="mb-3">
          <p className="mb-1 text-[10px] font-medium text-text-muted">
            Link tasks
          </p>
          <div className="max-h-28 space-y-1 overflow-y-auto rounded border border-border-subtle bg-bg-page p-1">
            {tasks.map((task) => (
              <label
                key={task.id}
                className="flex cursor-pointer items-start gap-2 rounded px-1.5 py-1 text-[11px] text-text-primary hover:bg-bg-chip"
              >
                <input
                  type="checkbox"
                  checked={selectedTaskIds.includes(task.id)}
                  onChange={() =>
                    setSelectedTaskIds((current) =>
                      current.includes(task.id)
                        ? current.filter((id) => id !== task.id)
                        : [...current, task.id],
                    )
                  }
                  className="mt-0.5"
                  aria-label={`Link ${task.title}`}
                />
                <span className="min-w-0 flex-1 truncate">{task.title}</span>
              </label>
            ))}
          </div>
        </div>
      )}

      {error && <p className="mb-2 text-[10px] text-accent-red">{error}</p>}

      <button
        type="submit"
        className="w-full rounded bg-accent-gold px-3 py-1.5 text-[11px] font-medium text-white hover:bg-accent-gold-dark"
      >
        Create slot
      </button>
    </form>
  );
}
