import {
  useEffect,
  useMemo,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import {
  addMinutesToTime,
  buildDateTime,
  compareTimes,
  normalizeSlotTitle,
} from "../lib/plannerSlots";
import { lifeAreaLabel } from "../lib/lifeArea";
import type {
  Goal,
  PlannerTaskSummary,
  PlannerTimeBlock,
  SlotUpdateRequest,
  LifeArea,
} from "../types/api";
import { GoalLinkPicker } from "./GoalLinkPicker";
import { TaskLinkPicker } from "./TaskLinkPicker";

interface SlotEditorProps {
  block: PlannerTimeBlock;
  anchorRect: { top: number; bottom?: number; left: number; width: number };
  tasks: PlannerTaskSummary[];
  goals: Goal[];
  otherLinkedIds?: Set<string>;
  onUpdate: (id: string, data: SlotUpdateRequest) => void | Promise<void>;
  onDelete: (id: string) => void;
  onClose: () => void;
}

const BLOCK_TYPES: { value: PlannerTimeBlock["block_type"]; label: string }[] =
  [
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
  goals,
  otherLinkedIds,
  onUpdate,
  onDelete,
  onClose,
}: SlotEditorProps) {
  const ref = useRef<HTMLDivElement>(null);
  const datePart = datePartFromDateTime(block.starts_at);
  const [title, setTitle] = useState(block.title);
  const [startTime, setStartTime] = useState(formatTime(block.starts_at));
  const [endTime, setEndTime] = useState(() => {
    const start = formatTime(block.starts_at);
    const end = formatTime(block.ends_at ?? block.starts_at);
    return compareTimes(start, end) >= 0 ? addMinutesToTime(start, 1) : end;
  });
  const [blockType, setBlockType] = useState(block.block_type);
  const [lifeArea, setLifeArea] = useState<LifeArea>(
    block.life_area ?? "personal",
  );
  const [lifeAreaTouched, setLifeAreaTouched] = useState(false);
  const [selectedTaskIds, setSelectedTaskIds] = useState<string[]>(() =>
    block.tasks.map((task) => task.id),
  );
  const [selectedGoalId, setSelectedGoalId] = useState<string | null>(
    () => block.goal?.id ?? null,
  );
  const [error, setError] = useState<string | null>(null);

  const [positionStyle, setPositionStyle] = useState<React.CSSProperties>(
    () => {
      const initialTop = anchorRect.bottom === undefined ? anchorRect.top : anchorRect.bottom + 4;
      return {
        top: initialTop,
        left: anchorRect.left,
        width: Math.max(anchorRect.width, 260),
        maxHeight: `calc(100vh - ${initialTop}px - 1rem)`,
        zIndex: 9999,
      };
    },
  );

  useLayoutEffect(() => {
    if (ref.current) {
      const rect = ref.current.getBoundingClientRect();
      if (rect.height === 0) return; // Skip in JSDOM / hidden state

      const anchorBottom =
        anchorRect.bottom !== undefined
          ? anchorRect.bottom
          : anchorRect.top + 48;
      const defaultTop = anchorBottom + 4;
      const spaceBelow = window.innerHeight - defaultTop;
      const defaultMaxHeightBelow = spaceBelow - 16;
      const spaceAbove = anchorRect.top - 16;

      if (rect.height > spaceBelow && spaceAbove > spaceBelow) {
        setPositionStyle({
          bottom: window.innerHeight - anchorRect.top + 4,
          left: anchorRect.left,
          width: Math.max(anchorRect.width, 260),
          maxHeight: `${spaceAbove}px`,
          zIndex: 9999,
        });
      } else {
        setPositionStyle({
          top: defaultTop,
          left: anchorRect.left,
          width: Math.max(anchorRect.width, 260),
          maxHeight: `${defaultMaxHeightBelow}px`,
          zIndex: 9999,
        });
      }
    }
  }, [anchorRect]);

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
  const resolvedLifeArea: LifeArea =
    lifeAreaTouched || selectedLifeAreas.size !== 1
      ? lifeArea
      : (Array.from(selectedLifeAreas)[0] as LifeArea);

  const autoDerivedGoalId = useMemo(() => {
    const selectedTasksList = selectedTaskIds
      .map((id) => tasksById.get(id))
      .filter((t): t is PlannerTaskSummary => Boolean(t));
    const goalsFromTasks = selectedTasksList
      .map((t) => t.goal_id)
      .filter((g): g is string => g !== null);
    if (goalsFromTasks.length > 0 && new Set(goalsFromTasks).size === 1) {
      return goalsFromTasks[0];
    }
    return null;
  }, [selectedTaskIds, tasksById]);
  const isGoalReadOnly =
    selectedTaskIds.length > 0 && autoDerivedGoalId !== null;
  const effectiveGoalId = isGoalReadOnly ? autoDerivedGoalId : selectedGoalId;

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

  const handleSubmit = async (event: FormEvent) => {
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

    try {
      await onUpdate(block.id, {
        title: normalizedTitle,
        starts_at: buildDateTime(datePart, startTime),
        ends_at: buildDateTime(datePart, endTime),
        block_type: blockType,
        life_area: resolvedLifeArea,
        task_ids: selectedTaskIds,
        goal_id: effectiveGoalId,
        effort_category:
          blockType === "task"
            ? (derivedEffortCategory as SlotUpdateRequest["effort_category"])
            : null,
      });
      onClose();
    } catch {
      setError("Couldn't save slot. Try again.");
    }
  };

  return (
    <div
      ref={ref}
      className="fixed min-w-[240px] overflow-y-auto overscroll-contain rounded-lg border border-border-default bg-bg-card p-3 shadow-lg"
      style={positionStyle}
      role="dialog"
      aria-label="Edit slot"
    >
      <form onSubmit={handleSubmit}>
        <div className="mb-3 flex items-center justify-between">
          <div>
            <p className="text-[11px] font-medium text-text-primary">
              Edit slot
            </p>
            <p className="text-[10px] text-text-dim">
              {formatTime(block.starts_at)} - {formatTime(block.ends_at ?? block.starts_at)}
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
                  resolvedLifeArea === area
                    ? "border-accent-gold bg-accent-gold text-white"
                    : "border-border-default bg-bg-page text-text-primary hover:border-accent-gold-pale"
                }`}
                aria-pressed={resolvedLifeArea === area}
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
            {lifeAreaLabel(resolvedLifeArea)}.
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

        <div className="mb-3">
          <GoalLinkPicker
            goals={goals}
            selectedGoalId={effectiveGoalId}
            onChange={setSelectedGoalId}
            readOnly={isGoalReadOnly}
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
