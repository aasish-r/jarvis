import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { TaskRow, Text } from "../ui";
import { completeTask } from "../api/tasks";
import {
  occurrenceDayToken,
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
  const isMissed = task.missed === true;
  const isAiSuggested = task.ai_reasoning !== null;
  const lifeArea = task.life_area ?? "personal";
  const badges = taskBadges(task);
  const badgeFor = (id: TaskBadgeId) => badges.find((badge) => badge.id === id);
  const dayToken = occurrenceDayToken(task);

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
    if (isDone || isMissed) return;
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

  const meta = (
    <div className="flex flex-wrap items-center gap-1.5">
      {badgeFor("priority") && (
        <span className="text-xs px-1.5 py-0.5 rounded-lg bg-danger-bg text-accent-red">
          {badgeFor("priority")?.label}
        </span>
      )}
      {badgeFor("goal") && (
        <span className="text-xs px-1.5 py-0.5 rounded-lg bg-accent-gold-pale text-accent-umber">
          {badgeFor("goal")?.label}
        </span>
      )}
      {badgeFor("repeat") && (
        <span
          className="text-xs px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted"
          aria-label={badgeFor("repeat")?.ariaLabel}
        >
          {badgeFor("repeat")?.label}
        </span>
      )}
      {dayToken && (
        <Text variant="label" aria-label={dayToken.ariaLabel}>
          {dayToken.label}
        </Text>
      )}
      {badgeFor("missed") && (
        <span className="text-xs px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-dim">
          {badgeFor("missed")?.label}
        </span>
      )}
      <LifeAreaChip lifeArea={lifeArea} />
      {badgeFor("effort") && (
        <span className="text-xs px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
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
      {isAiSuggested && task.ai_reasoning && (
        <p className="w-full text-body-sm text-text-dim italic">
          &ldquo;{task.ai_reasoning}&rdquo;
        </p>
      )}
    </div>
  );

  return (
    <TaskRow
      as="div"
      density="compact"
      rootRef={setNodeRef}
      style={style}
      rootProps={{
        ...listeners,
        ...attributes,
        onClick: (e) => {
          // Only open detail on plain clicks — dnd-kit filters out drags before
          // firing click, but guard against accidental clicks during drag.
          if (isDragging) return;
          // `e.detail` === 0 for synthetic keyboard activations; ignore those.
          if (e.detail === 0) return;
          onOpenDetail(task);
        },
        role: "button",
        tabIndex: 0,
        onKeyDown: (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            onOpenDetail(task);
          }
        },
      }}
      testId="task-card"
      title={task.title}
      eyebrow={`#${task.reference_number}`}
      state={isDone ? "done" : "open"}
      strike="line"
      reopenable={false}
      toggleLabel={`Complete ${task.title}`}
      toggleSpacer={isMissed}
      onToggle={() => void handleCheck()}
      meta={meta}
      note={badgeFor("estimate")?.label}
      className={`group bg-bg-card border-border-default rounded-lg cursor-grab active:cursor-grabbing hover:border-border-focus ${borderClass} ${isDone ? "opacity-50 motion-safe:transition-all motion-safe:duration-300 motion-safe:ease-out" : ""} ${isMissed ? "opacity-60" : ""} ${isDragging ? "opacity-50" : ""}`}
    />
  );
}
