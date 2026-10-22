import {
  DndContext,
  DragOverlay,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
  type DragStartEvent,
} from "@dnd-kit/core";
import { useState, type ReactNode } from "react";
import type { TaskResponse } from "../types/tasks";
import { DraggableTaskChip } from "./DraggableTaskChip";

export interface WorkspaceDndProps {
  children: ReactNode;
  onDragEnd: (event: DragEndEvent) => void;
  onDragStart?: (event: DragStartEvent) => void;
  onDragCancel?: () => void;
  /**
   * Optional custom drag overlay, given the active draggable's `data`. Return a
   * node to render that overlay; return `null` to fall back to the default
   * `DraggableTaskChip` overlay (which covers the Tasks Workspace). This lets
   * the Planner Workspace customise only its slot drags and reuse the task
   * overlay for backlog drags.
   */
  renderOverlay?: (active: Record<string, unknown>) => ReactNode;
}

function DefaultTaskOverlay({ active }: { active: Record<string, unknown> }) {
  const task = active.task as TaskResponse | undefined;
  if (!task) return null;
  return (
    <div className="rotate-2 shadow-floating">
      <DraggableTaskChip
        task={task}
        dragId="workspace-overlay"
        dragData={{}}
        suggestedTime={(active.suggestedTime as string) ?? null}
        reasoning={(active.reasoning as string) ?? null}
        onClick={() => {}}
      />
    </div>
  );
}

/**
 * The drag surface a Workspace owns. Replaces the old shell-global
 * `DndContext` + `DragOverlay`: it holds the sensors and active-drag state, and
 * renders a DragOverlay so a Workspace can offer drag affordances while a Pane
 * (which never mounts this) stays static. Cross-Workspace drag is deferred.
 */
export function WorkspaceDnd({
  children,
  onDragEnd,
  onDragStart,
  onDragCancel,
  renderOverlay,
}: WorkspaceDndProps) {
  const [activeDragData, setActiveDragData] = useState<Record<
    string,
    unknown
  > | null>(null);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
  );

  function handleDragStart(event: DragStartEvent) {
    setActiveDragData(
      (event.active.data.current as Record<string, unknown>) ?? {},
    );
    onDragStart?.(event);
  }

  function handleDragEnd(event: DragEndEvent) {
    setActiveDragData(null);
    onDragEnd(event);
  }

  function handleDragCancel() {
    setActiveDragData(null);
    onDragCancel?.();
  }

  return (
    <DndContext
      sensors={sensors}
      onDragStart={handleDragStart}
      onDragEnd={handleDragEnd}
      onDragCancel={handleDragCancel}
    >
      {children}
      <DragOverlay>
        {activeDragData
          ? (renderOverlay?.(activeDragData) ?? (
              <DefaultTaskOverlay active={activeDragData} />
            ))
          : null}
      </DragOverlay>
    </DndContext>
  );
}
