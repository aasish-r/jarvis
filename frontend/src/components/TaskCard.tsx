import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { completeTask } from "../api/tasks";
import { useTaskSelection } from "../contexts/TaskSelectionContext";
import {
  taskBadges,
  taskBorder,
  type TaskBadgeId,
} from "../lib/taskPresentation";
import { LifeAreaChip } from "./LifeAreaChip";
import type { TaskResponse } from "../types/tasks";

interface Props {
  task: TaskResponse;
  onUpdate: () => void;
  onOpenDetail: (task: TaskResponse) => void;
}

export function TaskCard({ task, onUpdate, onOpenDetail }: Props) {
  const isDone = task.status === "done";
  const isAiSuggested = task.ai_reasoning !== null;
  const lifeArea = task.life_area ?? "personal";
  const badges = taskBadges(task);
  const badgeFor = (id: TaskBadgeId) => badges.find((badge) => badge.id === id);

  const { selectable, selectedIds, toggle } = useTaskSelection();
  const selected = selectable && selectedIds.has(task.id);

  const {
    attributes,
    listeners,
    setNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({
    id: `task-${task.id}`,
    data: { type: "scheduled", task },
    // Selecting replaces dragging on the card: in select mode the whole row is
    // the checkbox, so drag-to-schedule stays untouched when not selecting.
    disabled: selectable,
  });

  const style: React.CSSProperties = {
    ...(transform
      ? {
          transform: CSS.Translate.toString(transform),
          opacity: isDragging ? 0.5 : 1,
        }
      : {}),
    transition,
    order: isDone ? 9999 : 0,
  };

  async function handleCheck() {
    if (isDone) return;
    try {
      await completeTask(task.id);
    } catch {
      // The write may still have persisted server-side even when the response
      // is lost or errors, so reconcile below rather than staying stale.
    } finally {
      onUpdate();
    }
  }

  const borderClass = taskBorder(task);

  return (
    <div
      ref={setNodeRef}
      style={style}
      {...(selectable ? {} : listeners)}
      {...(selectable ? {} : attributes)}
      className={`bg-bg-card border border-border-default rounded-lg p-3 flex items-start gap-3 transition-colors ${selectable ? "cursor-pointer" : "cursor-grab active:cursor-grabbing hover:border-border-focus"} ${selected ? "ring-1 ring-accent-gold" : ""} ${borderClass} ${isDone ? "opacity-50 motion-safe:transition-all motion-safe:duration-300 motion-safe:ease-out" : ""} ${isDragging ? "opacity-50" : ""}`}
      onClick={(e) => {
        // Only open detail on plain clicks — dnd-kit filters out drags before
        // firing click, but guard against accidental clicks during drag.
        if (isDragging) return;
        if (selectable) {
          toggle(task.id);
          return;
        }
        // `e.detail` === 0 for synthetic keyboard activations; ignore those.
        if (e.detail === 0) return;
        onOpenDetail(task);
      }}
      role={selectable ? "checkbox" : "button"}
      aria-checked={selectable ? selected : undefined}
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          if (selectable) toggle(task.id);
          else onOpenDetail(task);
        }
      }}
    >
      {selectable && (
        <span
          aria-hidden
          className={`w-[18px] h-[18px] rounded-full border-[1.5px] shrink-0 mt-0.5 flex items-center justify-center transition-colors ${
            selected
              ? "bg-accent-gold border-accent-gold"
              : "border-border-default"
          }`}
        >
          {selected && <span className="text-white text-tiny">&#10003;</span>}
        </span>
      )}
      <button
        onClick={(e) => {
          e.stopPropagation();
          handleCheck();
        }}
        className={`w-[18px] h-[18px] rounded-full border-[1.5px] shrink-0 mt-0.5 flex items-center justify-center transition-colors ${
          isDone
            ? "bg-accent-gold border-accent-gold"
            : "border-border-default hover:border-accent-gold"
        }`}
      >
        {isDone && <span className="text-white text-tiny">&#10003;</span>}
      </button>

      <div className="flex-1 min-w-0">
        <p className="text-tiny tracking-wide text-text-dim">
          #{task.reference_number}
        </p>
        <p
          className={`text-body-sm leading-snug ${isDone ? "line-through text-text-dim" : "text-text-primary"}`}
        >
          {task.title}
        </p>

        <div className="flex flex-wrap gap-1.5 mt-1">
          {badgeFor("priority") && (
            <span className="text-micro uppercase tracking-wide px-1.5 py-0.5 rounded-lg bg-danger-bg text-accent-red">
              {badgeFor("priority")?.label}
            </span>
          )}
          {badgeFor("goal") && (
            <span className="text-micro px-1.5 py-0.5 rounded-lg bg-accent-gold-pale text-accent-gold">
              {badgeFor("goal")?.label}
            </span>
          )}
          <LifeAreaChip lifeArea={lifeArea} />
          {badgeFor("effort") && (
            <span className="text-micro px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
              {badgeFor("effort")?.label}
            </span>
          )}
          {badgeFor("comments") && (
            <span
              className="text-xs text-text-muted ml-1"
              aria-label={badgeFor("comments")?.ariaLabel}
            >
              {badgeFor("comments")?.label}
            </span>
          )}
        </div>

        {isAiSuggested && task.ai_reasoning && (
          <p className="text-label text-text-dim italic mt-1">
            &ldquo;{task.ai_reasoning}&rdquo;
          </p>
        )}
      </div>

      {badgeFor("estimate") && (
        <span className="text-label text-text-dim shrink-0 mt-0.5">
          {badgeFor("estimate")?.label}
        </span>
      )}
    </div>
  );
}
