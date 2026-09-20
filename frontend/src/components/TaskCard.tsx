import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { completeTask } from "../api/tasks";
import { LifeAreaChip } from "./LifeAreaChip";
import type { TaskResponse } from "../types/tasks";

interface Props {
  task: TaskResponse;
  onUpdate: () => void;
  onOpenDetail: (task: TaskResponse) => void;
}

export function TaskCard({ task, onUpdate, onOpenDetail }: Props) {
  const isDone = task.status === "done";
  const isHighPriority = task.priority <= 2;
  const isAiSuggested = task.ai_reasoning !== null;
  const lifeArea = task.life_area ?? "personal";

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

  const borderClass = isHighPriority
    ? "border-l-[3px] border-l-accent-red"
    : isAiSuggested
      ? "border-l-[3px] border-l-accent-gold bg-bg-edit"
      : "";

  return (
    <div
      ref={setNodeRef}
      style={style}
      {...listeners}
      {...attributes}
      className={`bg-bg-card border border-border-default rounded-lg p-3 flex items-start gap-3 cursor-grab active:cursor-grabbing hover:border-border-focus transition-colors ${borderClass} ${isDone ? "opacity-50 motion-safe:transition-all motion-safe:duration-300 motion-safe:ease-out" : ""} ${isDragging ? "opacity-50" : ""}`}
      onClick={(e) => {
        // Only open detail on plain clicks — dnd-kit filters out drags before
        // firing click, but guard against accidental clicks during drag.
        if (isDragging) return;
        // `e.detail` === 0 for synthetic keyboard activations; ignore those.
        if (e.detail === 0) return;
        onOpenDetail(task);
      }}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onOpenDetail(task);
        }
      }}
    >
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
        <p className="text-tiny tracking-wide text-text-dim">#{task.reference_number}</p>
        <p
          className={`text-body-sm leading-snug ${isDone ? "line-through text-text-dim" : "text-text-primary"}`}
        >
          {task.title}
        </p>

        <div className="flex flex-wrap gap-1.5 mt-1">
          {isHighPriority && (
            <span className="text-micro uppercase tracking-wide px-1.5 py-0.5 rounded-lg bg-danger-bg text-accent-red">
              P{task.priority}
            </span>
          )}
          {task.priority >= 4 && (
            <span className="text-micro uppercase tracking-wide px-1.5 py-0.5 rounded-lg bg-danger-bg text-accent-red">
              P{task.priority}
            </span>
          )}
          {task.goal_id && (
            <span className="text-micro px-1.5 py-0.5 rounded-lg bg-accent-gold-pale text-accent-gold">
              &#8627; goal
            </span>
          )}
          <LifeAreaChip lifeArea={lifeArea} />
          {task.effort_level && task.effort_category && (
            <span className="text-micro px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
              {task.effort_level} &middot; {task.effort_category}
            </span>
          )}
          {task.comment_count > 0 && (
            <span
              className="text-xs text-text-muted ml-1"
              aria-label={`${task.comment_count} comments`}
            >
              💬 {task.comment_count}
            </span>
          )}
        </div>

        {isAiSuggested && task.ai_reasoning && (
          <p className="text-label text-text-dim italic mt-1">
            &ldquo;{task.ai_reasoning}&rdquo;
          </p>
        )}
      </div>

      {task.estimated_minutes && (
        <span className="text-label text-text-dim shrink-0 mt-0.5">
          ~{task.estimated_minutes}m
        </span>
      )}
    </div>
  );
}
