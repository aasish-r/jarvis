import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { useTaskSelection } from "../contexts/TaskSelectionContext";
import {
  isOverdue,
  taskBadges,
  taskBorder,
  type TaskBadgeId,
} from "../lib/taskPresentation";
import type { BoardStatus, TaskResponse } from "../types/tasks";
import { LifeAreaChip } from "./LifeAreaChip";

interface Props {
  task: TaskResponse;
  column: BoardStatus;
  onOpen: (task: TaskResponse) => void;
  /**
   * When true, the card is in the process of being completed and renders the
   * fade-out completion animation (UI-SPEC I-03 / D-06). Defaults to false.
   * Reduced-motion users skip the animation via the motion-safe: prefix.
   */
  completing?: boolean;
}

function formatDate(iso: string): string {
  const d = new Date(iso + "T00:00:00");
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export function BoardCard({ task, column, onOpen, completing = false }: Props) {
  const { isSelected, toggle } = useTaskSelection();
  const selected = isSelected(task.id);

  const {
    attributes,
    listeners,
    setNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({
    id: task.id,
    data: { task, fromColumn: column },
  });

  const overdue = isOverdue(task, { column });
  const lifeArea = task.life_area ?? "personal";
  const badges = taskBadges(task, { priority: "always" });
  const badgeFor = (id: TaskBadgeId) => badges.find((badge) => badge.id === id);

  const borderClass = taskBorder(task, { weight: "thin", overdue });

  const style: React.CSSProperties = {
    transform: CSS.Translate.toString(transform),
    transition,
    opacity: isDragging ? 0.4 : 1,
  };

  return (
    <div
      ref={setNodeRef}
      style={style}
      {...attributes}
      {...listeners}
      data-task-id={task.id}
      className={`group relative bg-bg-card border border-border-default rounded-lg p-2.5 pr-7 mb-2 transition-colors hover:border-border-focus cursor-grab active:cursor-grabbing ${selected ? "ring-1 ring-accent-gold" : ""} ${borderClass} ${completing ? "motion-safe:opacity-0 motion-safe:transition-opacity motion-safe:duration-200" : ""}`}
      onClick={(e) => {
        // Only open detail on plain clicks — dnd-kit filters out drags before
        // firing click, but guard against accidental clicks during drag.
        if (isDragging) return;
        // `e.detail` === 0 for synthetic keyboard activations; ignore those.
        if (e.detail === 0) return;
        onOpen(task);
      }}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onOpen(task);
        }
      }}
    >
      <button
        type="button"
        aria-label={
          selected ? `Deselect ${task.title}` : `Select ${task.title}`
        }
        aria-pressed={selected}
        onPointerDown={(e) => e.stopPropagation()}
        onKeyDown={(e) => e.stopPropagation()}
        onClick={(e) => {
          e.stopPropagation();
          toggle(task.id);
        }}
        className={`absolute right-2 top-2 flex h-4 w-4 items-center justify-center rounded-full border-[1.5px] transition-colors ${
          selected
            ? "bg-accent-gold border-accent-gold opacity-100"
            : "border-border-default bg-bg-card opacity-50 group-hover:opacity-100 hover:border-accent-gold"
        }`}
      >
        {selected && <span className="text-white text-micro">&#10003;</span>}
      </button>
      <div>
        <p className="text-tiny tracking-wide text-text-dim">
          #{task.reference_number}
        </p>
        <p className="text-body-sm leading-snug text-text-primary">
          {task.title}
        </p>
      </div>

      <div className="flex flex-wrap gap-1.5 mt-1.5">
        {badgeFor("priority") && (
          <span className="text-micro uppercase tracking-wide px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
            {badgeFor("priority")?.label}
          </span>
        )}
        {badgeFor("estimate") && (
          <span className="text-micro px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
            {badgeFor("estimate")?.label}
          </span>
        )}
        {badgeFor("goal") && (
          <span className="text-micro px-1.5 py-0.5 rounded-lg bg-accent-gold-pale text-accent-gold">
            {badgeFor("goal")?.label}
          </span>
        )}
        {badgeFor("repeat") && (
          <span
            className="text-micro px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted"
            aria-label={badgeFor("repeat")?.ariaLabel}
          >
            {badgeFor("repeat")?.label}
          </span>
        )}
        {badgeFor("missed") && (
          <span className="text-micro px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-dim">
            {badgeFor("missed")?.label}
          </span>
        )}
        <LifeAreaChip lifeArea={lifeArea} />
      </div>

      {column === "scheduled" && task.scheduled_date && (
        <p
          className={`text-tiny mt-1.5 ${
            overdue ? "text-accent-red font-medium" : "text-text-dim"
          }`}
        >
          {overdue ? "Overdue · " : ""}
          {formatDate(task.scheduled_date)}
        </p>
      )}

      {task.due_date && column !== "scheduled" && (
        <p className="text-tiny text-text-dim mt-1.5">
          due {formatDate(task.due_date)}
        </p>
      )}
    </div>
  );
}
