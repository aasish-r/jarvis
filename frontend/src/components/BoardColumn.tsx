import { useDroppable } from "@dnd-kit/core";
import {
  SortableContext,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { Children, isValidElement, type ReactNode } from "react";
import type { BoardStatus } from "../types/api";

interface Props {
  status: BoardStatus;
  label: string;
  count: number;
  overdueCount?: number;
  children: ReactNode;
}

function extractTaskIds(children: ReactNode): string[] {
  // Children are <div data-task-id wrapping <BoardCard>>; pull task ids out
  // for SortableContext's required `items` prop.
  const ids: string[] = [];
  Children.forEach(children, (child) => {
    if (isValidElement<{ "data-task-id"?: string }>(child)) {
      const id = child.props["data-task-id"];
      if (id) ids.push(id);
    }
  });
  return ids;
}

export function BoardColumn({
  status,
  label,
  count,
  overdueCount = 0,
  children,
}: Props) {
  const { setNodeRef, isOver, active } = useDroppable({
    id: status,
    data: { columnStatus: status },
  });

  const suffix = overdueCount > 0 ? ` (${overdueCount} overdue)` : "";

  const fromColumn = (active?.data?.current?.fromColumn ??
    null) as BoardStatus | null;
  const isDragging = fromColumn !== null;
  // Pending review is illegal as a manual drop target.
  const illegal = status === "pending_review" && isDragging;
  // Pending review source restricts targets to backlog or skipped.
  const restrictedSource =
    fromColumn === "pending_review" &&
    status !== "confirmed" &&
    status !== "skipped";

  let dropClass = "border-border-subtle";
  if (isDragging && !illegal && !restrictedSource) {
    dropClass = isOver
      ? "border-accent-gold bg-accent-gold-pale/40 border-dashed"
      : "border-accent-gold-pale border-dashed";
  } else if (isDragging && (illegal || restrictedSource) && isOver) {
    dropClass = "border-accent-red border-dashed";
  }

  return (
    <div
      ref={setNodeRef}
      data-column={status}
      className={`flex flex-col min-w-[180px] flex-1 shrink-0 bg-bg-rail border rounded-lg p-2.5 transition-colors ${dropClass}`}
    >
      <header className="flex justify-between items-baseline mb-2 px-1">
        <span className="text-[10px] uppercase tracking-wider text-text-muted font-medium">
          {label}
        </span>
        <span className="text-[10px] text-text-dim">
          {count}
          {suffix}
        </span>
      </header>

      <div
        className="flex-1 overflow-y-auto min-h-[40px]"
        style={{ scrollbarGutter: "stable" }}
      >
        {count === 0 ? (
          <p className="text-[11px] text-text-dim italic px-1 py-2">No tasks</p>
        ) : (
          <SortableContext
            items={extractTaskIds(children)}
            strategy={verticalListSortingStrategy}
          >
            {children}
          </SortableContext>
        )}
      </div>
    </div>
  );
}
