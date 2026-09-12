import {
  DndContext,
  DragOverlay,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
  type DragStartEvent,
} from "@dnd-kit/core";
import { useCallback, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { useSettings } from "../hooks/useSettings";
import { PAGE_META } from "../lib/pages";
import { usePlannerPageStore } from "../stores/plannerPageStore";
import { useTasksPageStore } from "../stores/tasksPageStore";
import type { PageId } from "../types/api";
import type { TaskResponse } from "../types/tasks";
import { BellDropdown } from "./BellDropdown";
import { CompanionRail } from "./CompanionRail";
import { DraggableTaskChip } from "./DraggableTaskChip";
import { TopNav } from "./TopNav";

const PATH_TO_PAGE: Record<string, PageId> = {
  "/": "today",
  "/journal": "journal",
  "/learnings": "learnings",
  "/limitations": "settings",
  "/goals": "goals",
  "/progress": "progress",
  "/tasks": "tasks",
  "/planner": "planner",
  "/settings": "settings",
  "/mental-health": "mental_health",
  "/health": "whole_health",
};

interface Props {
  userName: string;
  onLogout: () => void;
}

export function AppShell({ userName, onLogout }: Props) {
  const { onDragEnd } = useTasksPageStore();
  const { onDragEnd: plannerOnDragEnd } = usePlannerPageStore();
  const location = useLocation();
  const isPlannerRoute = location.pathname.startsWith("/planner");
  const pageId = isPlannerRoute
    ? "planner"
    : (PATH_TO_PAGE[location.pathname] ?? "today");
  const pageMeta = PAGE_META[pageId] ?? PAGE_META.today;
  const { settings, update } = useSettings();
  const railCollapsed = settings?.rail_collapsed_by_page[pageId] ?? false;
  const showRail = pageId !== "planner" && pageMeta.supportedWidgets.length > 0;

  const toggleRail = useCallback(async () => {
    await update({
      rail_collapsed_by_page: {
        ...settings?.rail_collapsed_by_page,
        [pageId]: !railCollapsed,
      },
    });
  }, [update, settings, pageId, railCollapsed]);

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
    plannerOnDragEnd?.(event);
  }

  const dragTask = activeDragData?.task as TaskResponse | undefined;

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
  );

  return (
    <div className="min-h-screen bg-bg-page flex flex-col">
      <TopNav
        userName={userName}
        onLogout={onLogout}
        bellSlot={<BellDropdown />}
        railCollapsed={showRail ? railCollapsed : undefined}
        onToggleRail={showRail ? toggleRail : undefined}
      />
      <DndContext
        sensors={sensors}
        onDragStart={handleDragStart}
        onDragEnd={handleDragEnd}
      >
        {isPlannerRoute ? (
          <Outlet />
        ) : (
          <div className="flex flex-col md:flex-row flex-1">
            <main className="flex-1 min-w-0 px-6 py-8 md:px-12 md:py-10">
              <Outlet />
            </main>
            {showRail ? <CompanionRail /> : null}
          </div>
        )}
        <DragOverlay>
          {dragTask && (
            <div className="rotate-2 shadow-floating">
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
