import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import {
  buildDateTime,
  compareTimes,
  normalizeSlotTitle,
} from "../lib/plannerSlots";
import { lifeAreaLabel } from "../lib/lifeArea";
import type {
  PlannerTaskSummary,
  PlannerTimeBlock,
  SlotUpdateRequest,
  LifeArea,
} from "../types/api";
import { TaskLinkPicker } from "./TaskLinkPicker";

interface SlotEditorProps {
  block: PlannerTimeBlock;
  anchorRect: { top: number; left: number; width: number };
  tasks: PlannerTaskSummary[];
  otherLinkedIds?: Set<string>;
  onUpdate: (id: string, data: SlotUpdateRequest) => void;
  onDelete: (id: string) => void;
  onClose: () => void;
}

const BLOCK_TYPES: { value: PlannerTimeBlock["block_type"]; label: string }[] = [
  { value: "task", label: "Task" },
  { value: "focus", label: "Focus" },
  { value: "personal", label: "Personal" },
  { value: "break", label: "Break" },
  { value: "meeting", label: "Meeting" },
];

const LIFE_AREAS: LifeArea[] = ["work", "personal"];

function formatTime(isoOrTime: string): string {
  if (isoOrTime.includes("T")) {
    return isoOrTime.split("T")[1].slice(0, 5);
  }
  return isoOrTime.slice(0, 5);
}

function datePartFromDateTime(startsAt: string): string {
  if (startsAt.includes("T")) {
    return startsAt.split("T")[0];
  }
  return new Date().toISOString().slice(0, 10);
}

export function SlotEditor({
  block,
  anchorRect,
  tasks,
  otherLinkedIds,
  onUpdate,
  onDelete,
  onClose,
}: SlotEditorProps) {
  const ref = useRef<HTMLDivElement>(null);
  const datePart = datePartFromDateTime(block.starts_at);
  const [title, setTitle] = useState(block.title);
  const [startTime, setStartTime] = useState(formatTime(block.starts_at));
  const [endTime, setEndTime] = useState(formatTime(block.ends_at));
  const [blockType, setBlockType] = useState(block.block_type);
  const [lifeArea, setLifeArea] = useState<LifeArea>(
    block.life_area ?? "personal",
  );
  const [lifeAreaTouched, setLifeAreaTouched] = useState(false);
  const [selectedTaskIds, setSelectedTaskIds] = useState<string[]>(
    () => block.tasks.map((task) => task.id),
  );
  const [error, setError] = useState<string | null>(null);

  const tasksById = useMemo(() => {
    const map = new Map<string, PlannerTaskSummary>();
    tasks.forEach((task) => map.set(task.id, task));
    block.tasks.forEach((task) => {
      if (!map.has(task.id)) map.set(task.id, task);
    });
    return map;
  }, [tasks, block.tasks]);

  const pickerTasks = useMemo(
    () => Array.from(tasksById.values()),
    [tasksById],
  );

  const derivedEffortCategory = useMemo(() => {
    for (const id of selectedTaskIds) {
      const t = tasksById.get(id);
      if (t?.effort_category) return t.effort_category;
    }
    return null;
  }, [selectedTaskIds, tasksById]);
  const selectedLifeAreas = useMemo(
    () =>
      new Set(
        selectedTaskIds
          .map((id) => tasksById.get(id)?.life_area)
          .filter(Boolean),
      ),
    [selectedTaskIds, tasksById],
  );
  const hasMixedLinkedLifeAreas = selectedLifeAreas.size > 1;

  useEffect(() => {
    if (lifeAreaTouched) return;
    const nextLifeArea: LifeArea =
      selectedLifeAreas.size === 1
        ? (Array.from(selectedLifeAreas)[0] as LifeArea)
        : block.life_area ?? "personal";
    if (lifeArea !== nextLifeArea) {
      setLifeArea(nextLifeArea);
    }
  }, [block.life_area, lifeArea, lifeAreaTouched, selectedLifeAreas]);

  // Click-outside handler
  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        onClose();
      }
    }
    // Delay listener attachment to avoid immediate close from the same click
    const timer = setTimeout(() => {
      document.addEventListener("mousedown", handleClickOutside);
    }, 0);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, [onClose]);

  // Close on Escape
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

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

    onUpdate(block.id, {
      title: normalizedTitle,
      starts_at: buildDateTime(datePart, startTime),
      ends_at: buildDateTime(datePart, endTime),
      block_type: blockType,
      life_area: lifeArea,
      task_ids: selectedTaskIds,
      effort_category:
        blockType === "task"
          ? (derivedEffortCategory as SlotUpdateRequest["effort_category"])
          : null,
    });
    onClose();
  };

  return (
    <div
      ref={ref}
      className="fixed min-w-[240px] rounded-lg border border-border-default bg-bg-card p-3 shadow-lg"
      style={{
        top: anchorRect.top,
        left: anchorRect.left,
        width: Math.max(anchorRect.width, 260),
        zIndex: 9999,
      }}
      role="dialog"
      aria-label="Edit slot"
    >
      <form onSubmit={handleSubmit}>
        <div className="mb-3 flex items-center justify-between">
          <div>
            <p className="text-[11px] font-medium text-text-primary">Edit slot</p>
            <p className="text-[10px] text-text-dim">
              {formatTime(block.starts_at)} - {formatTime(block.ends_at)}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded px-1.5 py-0.5 text-[11px] text-text-dim hover:text-text-primary"
            aria-label="Close slot editor"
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
          <p className="mb-1 text-[10px] font-medium text-text-muted">
            Life area
          </p>
          <div className="grid grid-cols-2 gap-1">
            {LIFE_AREAS.map((area) => (
              <button
                key={area}
                type="button"
                onClick={() => {
                  setLifeArea(area);
                  setLifeAreaTouched(true);
                }}
                className={`rounded border px-2 py-1 text-[10px] transition-colors ${
                  lifeArea === area
                    ? "border-accent-gold bg-accent-gold text-white"
                    : "border-border-default bg-bg-page text-text-primary hover:border-accent-gold-pale"
                }`}
                aria-pressed={lifeArea === area}
              >
                {lifeAreaLabel(area)}
              </button>
            ))}
          </div>
        </div>

        <label className="mb-2 block text-[10px] font-medium text-text-muted">
          Slot type
          <select
            value={blockType}
            onChange={(event) =>
              setBlockType(event.target.value as PlannerTimeBlock["block_type"])
            }
            className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
          >
            {BLOCK_TYPES.map((type) => (
              <option key={type.value} value={type.value}>
                {type.label}
              </option>
            ))}
          </select>
        </label>

        {hasMixedLinkedLifeAreas && (
          <p className="mb-2 rounded border border-[#e3d5b8] bg-[#fff9ee] px-2 py-1 text-[10px] text-[#8b6a35]">
            Linked tasks include both work and personal. This block is marked{" "}
            {lifeAreaLabel(lifeArea)}.
          </p>
        )}

        <div className="mb-3">
          <TaskLinkPicker
            tasks={pickerTasks}
            selectedIds={selectedTaskIds}
            onChange={setSelectedTaskIds}
            otherLinkedIds={otherLinkedIds}
          />
        </div>

        {error && <p className="mb-2 text-[10px] text-accent-red">{error}</p>}

        <div className="mt-3 flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => {
              onDelete(block.id);
              onClose();
            }}
            className="rounded border border-border-default px-2 py-1.5 text-[11px] text-accent-red hover:border-accent-red"
          >
            Delete slot
          </button>
          <button
            type="submit"
            className="rounded bg-accent-gold px-3 py-1.5 text-[11px] font-medium text-white hover:bg-accent-gold-dark"
          >
            Save changes
          </button>
        </div>
      </form>
    </div>
  );
}
