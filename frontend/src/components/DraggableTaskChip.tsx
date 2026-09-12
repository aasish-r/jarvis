import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { LifeAreaChip } from "./LifeAreaChip";
import type { TaskResponse } from "../types/tasks";

interface Props {
  task: TaskResponse;
  dragId: string;
  dragData: Record<string, unknown>;
  suggestedTime?: string | null;
  reasoning?: string | null;
  overdueDays?: number | null;
  onAccept?: () => void;
  onClick: () => void;
}

export function DraggableTaskChip({
  task,
  dragId,
  dragData,
  suggestedTime,
  reasoning,
  overdueDays,
  onAccept,
  onClick,
}: Props) {
  const {
    attributes,
    listeners,
    setNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({
    id: dragId,
    data: dragData,
  });

  const style = transform
    ? {
        transform: CSS.Translate.toString(transform),
        transition,
        opacity: isDragging ? 0.5 : 1,
      }
    : { transition };

  const isOverdue = overdueDays != null && overdueDays > 0;
  const isSuggestion = reasoning != null;
  const lifeArea = task.life_area ?? "personal";

  return (
    <div
      ref={setNodeRef}
      style={style}
      {...listeners}
      {...attributes}
      className={`bg-bg-card border rounded cursor-grab active:cursor-grabbing transition-colors ${
        isSuggestion
          ? "border-accent-gold-pale border-l-2 border-l-accent-gold"
          : isOverdue
            ? "border-border-default border-l-2 border-l-accent-red"
            : "border-border-default"
      } ${isDragging ? "opacity-50" : ""}`}
      onClick={(e) => {
        // Only open detail on plain clicks — dnd-kit filters out drags before
        // firing click, but guard against accidental clicks during drag.
        if (isDragging) return;
        // `e.detail` === 0 for synthetic keyboard activations; ignore those.
        if (e.detail === 0) return;
        onClick();
      }}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onClick();
        }
      }}
    >
      <div className="p-2 flex items-start gap-2">
        <div className="flex-1 min-w-0">
          <div className="flex justify-between items-center">
            <span className="text-label text-text-primary truncate">
              {task.title}
            </span>
            <LifeAreaChip lifeArea={lifeArea} />
            {suggestedTime && (
              <span className="text-tiny text-accent-gold shrink-0 ml-2">
                {suggestedTime.slice(0, 5)}
              </span>
            )}
          </div>
          {reasoning && (
            <p className="text-tiny text-text-dim italic mt-0.5 line-clamp-2">
              &ldquo;{reasoning}&rdquo;
            </p>
          )}
          {!isSuggestion && (
            <div className="flex gap-1.5 mt-0.5">
              {isOverdue && (
                <span className="text-micro text-accent-red">
                  {overdueDays}d late
                </span>
              )}
              {!isOverdue && (
                <span className="text-micro text-text-dim">
                  P{task.priority}
                </span>
              )}
              {task.effort_category && (
                <span className="text-micro text-text-dim">
                  &middot; {task.effort_category}
                </span>
              )}
            </div>
          )}
        </div>
        {onAccept && (
          <button
            onClick={(e) => {
              e.stopPropagation();
              onAccept();
            }}
            className="shrink-0 w-6 h-6 rounded bg-accent-gold text-white text-label flex items-center justify-center hover:opacity-80"
          >
            &#10003;
          </button>
        )}
      </div>
    </div>
  );
}
