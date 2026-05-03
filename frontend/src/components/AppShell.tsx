import {
  DndContext,
  DragOverlay,
  type DragEndEvent,
  type DragStartEvent,
} from "@dnd-kit/core";
import { useState } from "react";
import { Outlet } from "react-router-dom";
import { useTasksPageStore } from "../stores/tasksPageStore";
import type { Task } from "../types/api";
import { BellDropdown } from "./BellDropdown";
import { CompanionRail } from "./CompanionRail";
import { DraggableTaskChip } from "./DraggableTaskChip";
import { TopNav } from "./TopNav";

interface Props {
  userName: string;
  onLogout: () => void;
}

export function AppShell({ userName, onLogout }: Props) {
  const { onDragEnd } = useTasksPageStore();
  const [activeDragData, setActiveDragData] = useState<Record<
    string,
    unknown
  > | null>(null);

  function handleDragStart(event: DragStartEvent) {
    setActiveDragData(event.active.data.current as Record<string, unknown>);
  }

  function handleDragEnd(event: DragEndEvent) {
    setActiveDragData(null);
    onDragEnd?.(event);
  }

  const dragTask = activeDragData?.task as Task | undefined;

  return (
    <div className="min-h-screen bg-bg-page flex flex-col">
      <TopNav
        userName={userName}
        onLogout={onLogout}
        bellSlot={<BellDropdown />}
      />
      <DndContext onDragStart={handleDragStart} onDragEnd={handleDragEnd}>
        <div className="flex flex-col md:flex-row flex-1">
          <main className="flex-1 flex justify-center">
            <div className="w-full max-w-[640px] px-6 py-8 md:px-12 md:py-10">
              <Outlet />
            </div>
          </main>
          <CompanionRail />
        </div>
        <DragOverlay>
          {dragTask && (
            <div className="rotate-2 shadow-lg">
              <DraggableTaskChip
                task={dragTask}
                dragId="overlay"
                dragData={{}}
                suggestedTime={
                  (activeDragData?.suggestedTime as string) ?? null
                }
                reasoning={(activeDragData?.reasoning as string) ?? null}
                onClick={() => {}}
              />
            </div>
          )}
        </DragOverlay>
      </DndContext>
    </div>
  );
}
