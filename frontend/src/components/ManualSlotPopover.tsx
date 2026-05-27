import { useMemo, useState, type FormEvent } from "react";
import type {
  PlannerTaskSummary,
  SlotCreateRequest,
} from "../types/api";

type BlockType = SlotCreateRequest["block_type"];

interface Props {
  selectedDate: string;
  startTime: string;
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

const DURATION_OPTIONS = [30, 45, 60, 90, 120];

function addMinutes(time: string, minutes: number): string {
  const [hours, mins] = time.split(":").map(Number);
  const total = hours * 60 + mins + minutes;
  const endHours = String(Math.floor(total / 60) % 24).padStart(2, "0");
  const endMins = String(total % 60).padStart(2, "0");
  return `${endHours}:${endMins}`;
}

export function ManualSlotPopover({
  selectedDate,
  startTime,
  tasks,
  onCreate,
  onClose,
}: Props) {
  const [title, setTitle] = useState("");
  const [blockType, setBlockType] = useState<BlockType>("focus");
  const [duration, setDuration] = useState(30);
  const [selectedTaskIds, setSelectedTaskIds] = useState<string[]>([]);

  const endTime = useMemo(
    () => addMinutes(startTime, duration),
    [startTime, duration],
  );

  const selectedTasks = tasks.filter((task) => selectedTaskIds.includes(task.id));
  const effortCategory =
    selectedTasks.find((task) => task.effort_category)?.effort_category ?? null;

  const toggleTask = (taskId: string) => {
    setSelectedTaskIds((current) =>
      current.includes(taskId)
        ? current.filter((id) => id !== taskId)
        : [...current, taskId],
    );
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    onCreate({
      block_type: blockType,
      source: "manual",
      starts_at: `${selectedDate}T${startTime}:00`,
      ends_at: `${selectedDate}T${endTime}:00`,
      notes: title.trim() || null,
      task_ids: selectedTaskIds,
      effort_category: effortCategory as SlotCreateRequest["effort_category"],
    });
    onClose();
  };

  return (
    <form
      onSubmit={handleSubmit}
      onClick={(event) => event.stopPropagation()}
      className="absolute z-40 rounded-lg border border-border-default bg-bg-card p-3 shadow-lg"
      style={{ top: 0, left: 60, width: 280 }}
      aria-label={`Create slot at ${startTime}`}
    >
      <div className="mb-2 flex items-center justify-between">
        <div>
          <p className="text-[11px] font-medium text-text-primary">
            New slot
          </p>
          <p className="text-[10px] text-text-dim">
            {startTime} - {endTime}
          </p>
        </div>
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
          onChange={(event) => setTitle(event.target.value)}
          className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
          placeholder="Deep work, commute, dinner..."
        />
      </label>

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

      <label className="mb-2 block text-[10px] font-medium text-text-muted">
        Duration
        <select
          value={duration}
          onChange={(event) => setDuration(Number(event.target.value))}
          className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
        >
          {DURATION_OPTIONS.map((minutes) => (
            <option key={minutes} value={minutes}>
              {minutes} min
            </option>
          ))}
        </select>
      </label>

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
                  onChange={() => toggleTask(task.id)}
                  className="mt-0.5"
                  aria-label={`Link ${task.title}`}
                />
                <span className="min-w-0 flex-1 truncate">{task.title}</span>
              </label>
            ))}
          </div>
        </div>
      )}

      <button
        type="submit"
        className="w-full rounded bg-accent-gold px-3 py-1.5 text-[11px] font-medium text-white hover:bg-accent-gold-dark"
      >
        Create slot
      </button>
    </form>
  );
}
