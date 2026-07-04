import {
  useMemo,
  useState,
  useLayoutEffect,
  useRef,
  type FormEvent,
} from "react";
import {
  buildDateTime,
  compareTimes,
  normalizeSlotTitle,
} from "../lib/plannerSlots";
import { lifeAreaLabel } from "../lib/lifeArea";
import type {
  Goal,
  PlannerTaskSummary,
  SlotCreateRequest,
  LifeArea,
} from "../types/api";
import { GoalLinkPicker } from "./GoalLinkPicker";
import { TaskLinkPicker } from "./TaskLinkPicker";

type BlockType = SlotCreateRequest["block_type"];

interface Props {
  selectedDate: string;
  startTime: string;
  endTime: string;
  tasks: PlannerTaskSummary[];
  goals: Goal[];
  otherLinkedIds?: Set<string>;
  onCreate: (data: SlotCreateRequest) => void;
  onClose: () => void;
}

const BLOCK_TYPES: { value: BlockType; label: string }[] = [
  { value: "focus", label: "Focus" },
  { value: "personal", label: "Personal" },
  { value: "break", label: "Break" },
  { value: "task", label: "Task" },
  { value: "meeting", label: "Meeting" },
];

const LIFE_AREAS: LifeArea[] = ["work", "personal"];

export function ManualSlotPopover({
  selectedDate,
  startTime: initialStartTime,
  endTime: initialEndTime,
  tasks,
  goals,
  otherLinkedIds,
  onCreate,
  onClose,
}: Props) {
  const [title, setTitle] = useState("");
  const [startTime, setStartTime] = useState(initialStartTime);
  const [endTime, setEndTime] = useState(initialEndTime);
  const [blockType, setBlockType] = useState<BlockType>("focus");
  const [lifeArea, setLifeArea] = useState<LifeArea>("personal");
  const [lifeAreaTouched, setLifeAreaTouched] = useState(false);
  const [selectedTaskIds, setSelectedTaskIds] = useState<string[]>([]);
  const [selectedGoalId, setSelectedGoalId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const ref = useRef<HTMLFormElement>(null);
  const [positionStyle, setPositionStyle] = useState<React.CSSProperties>({
    top: 0,
    left: 60,
    width: 280,
  });

  useLayoutEffect(() => {
    if (ref.current) {
      const rect = ref.current.getBoundingClientRect();
      const parentRect = ref.current.parentElement?.getBoundingClientRect();

      // If the bottom of the popover goes beyond the viewport height minus 16px margin
      if (rect.bottom > window.innerHeight - 16) {
        setPositionStyle({
          bottom: 0,
          left: 60,
          width: 280,
          maxHeight: parentRect
            ? `${parentRect.bottom - 16}px`
            : "calc(100vh - 32px)",
          overflowY: "auto",
        });
      } else {
        setPositionStyle({
          top: 0,
          left: 60,
          width: 280,
          maxHeight: parentRect
            ? `${window.innerHeight - parentRect.top - 16}px`
            : "calc(100vh - 32px)",
          overflowY: "auto",
        });
      }
    }
  }, []);

  const selectedTasks = tasks.filter((task) =>
    selectedTaskIds.includes(task.id),
  );
  const effortCategory =
    selectedTasks.find((task) => task.effort_category)?.effort_category ?? null;
  const selectedLifeAreas = useMemo(
    () =>
      new Set(
        selectedTasks
          .map((task) => task.life_area ?? "personal")
          .filter(Boolean),
      ),
    [selectedTasks],
  );
  const hasMixedLinkedLifeAreas = selectedLifeAreas.size > 1;
  const resolvedLifeArea: LifeArea =
    lifeAreaTouched || selectedLifeAreas.size !== 1
      ? lifeArea
      : (Array.from(selectedLifeAreas)[0] as LifeArea);

  // Auto-derive goal from tasks: if all selected tasks share one goal, auto-set
  const autoDerivedGoalId = useMemo(() => {
    const goalsFromTasks = selectedTasks
      .map((t) => t.goal_id)
      .filter((g): g is string => g !== null);
    if (goalsFromTasks.length > 0 && new Set(goalsFromTasks).size === 1) {
      return goalsFromTasks[0];
    }
    return null;
  }, [selectedTasks]);
  const isGoalReadOnly =
    selectedTaskIds.length > 0 && autoDerivedGoalId !== null;
  const effectiveGoalId = isGoalReadOnly ? autoDerivedGoalId : selectedGoalId;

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
      life_area: resolvedLifeArea,
      task_ids: selectedTaskIds,
      goal_id: effectiveGoalId,
      effort_category: effortCategory as SlotCreateRequest["effort_category"],
    });
    onClose();
  };

  return (
    <form
      ref={ref}
      onSubmit={handleSubmit}
      onClick={(event) => event.stopPropagation()}
      onPointerDown={(event) => event.stopPropagation()}
      className="absolute z-40 rounded-lg border border-border-default bg-bg-card p-3 shadow-lg"
      style={positionStyle}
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

      {hasMixedLinkedLifeAreas && (
        <p className="mb-2 rounded border border-[#e3d5b8] bg-[#fff9ee] px-2 py-1 text-[10px] text-[#8b6a35]">
          Linked tasks include both work and personal. This block is marked{" "}
          {lifeAreaLabel(resolvedLifeArea)}.
        </p>
      )}

      {tasks.length > 0 && (
        <div className="mb-3">
          <TaskLinkPicker
            tasks={tasks}
            selectedIds={selectedTaskIds}
            onChange={setSelectedTaskIds}
            otherLinkedIds={otherLinkedIds}
          />
        </div>
      )}

      <div className="mb-3">
        <GoalLinkPicker
          goals={goals}
          selectedGoalId={effectiveGoalId}
          onChange={setSelectedGoalId}
          readOnly={isGoalReadOnly}
        />
      </div>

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
