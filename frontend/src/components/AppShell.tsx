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
import { Outlet, useLocation } from "react-router-dom";
import { usePlannerPageStore } from "../stores/plannerPageStore";
import type { TaskResponse } from "../types/tasks";
import { BellDropdown } from "./BellDropdown";
import { AssistantConversation } from "./AssistantConversation";
import { ConversationSpineProvider } from "./ConversationSpine";
import { DraggableTaskChip } from "./DraggableTaskChip";
import { PanelSet } from "./PanelSet";
import { SessionResolutionStarter } from "./SessionResolutionStarter";
import { TopNav } from "./TopNav";
import { useConversationSpine } from "./useConversationSpine";

interface Props {
  userName: string;
  onLogout: () => void;
}

export function AppShell({ userName, onLogout }: Props) {
  const location = useLocation();
  const { onDragEnd: plannerOnDragEnd } = usePlannerPageStore();
  const [homeConversationCollapsed, setHomeConversationCollapsed] = useState(false);
  // Workspace expand/collapse is keyed by the history entry, so every newly
  // opened Workspace starts collapsed and Back/forward restore the zone the
  // entry was last in. The Conversation lives at `/` and is never its own entry.
  const [expandedWorkspaceKeys, setExpandedWorkspaceKeys] = useState<
    ReadonlySet<string>
  >(() => new Set());
  const isWorkspace = location.pathname !== "/";
  const conversationCollapsed = isWorkspace
    ? !expandedWorkspaceKeys.has(location.key)
    : homeConversationCollapsed;

  function toggleConversation() {
    if (isWorkspace) {
      setExpandedWorkspaceKeys((keys) => {
        const next = new Set(keys);
        if (next.has(location.key)) {
          next.delete(location.key);
        } else {
          next.add(location.key);
        }
        return next;
      });
    } else {
      setHomeConversationCollapsed((collapsed) => !collapsed);
    }
  }
  const [activeDragData, setActiveDragData] = useState<Record<
    string,
    unknown
  > | null>(null);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
  );
  const dragTask = activeDragData?.task as TaskResponse | undefined;

  function handleDragStart(event: DragStartEvent) {
    setActiveDragData(event.active.data.current as Record<string, unknown>);
  }

  function handleDragEnd(event: DragEndEvent) {
    setActiveDragData(null);
    // The Tasks Workspace owns its own drag surface (WorkspaceDnd). Only the
    // Planner still bridges drags through the shell until its Workspace lands.
    plannerOnDragEnd?.(event);
  }

  return (
    <div className="min-h-screen bg-bg-page flex flex-col">
      <TopNav
        userName={userName}
        onLogout={onLogout}
        bellSlot={<BellDropdown />}
        railCollapsed={conversationCollapsed}
        onToggleRail={toggleConversation}
      />
      <DndContext
        sensors={sensors}
        onDragStart={handleDragStart}
        onDragEnd={handleDragEnd}
      >
        <ConversationSpineProvider>
          <SessionResolutionStarter />
          <div className="flex min-h-0 flex-1 flex-col md:flex-row">
            <aside
              className={`${conversationCollapsed ? "hidden md:flex md:w-14" : "flex md:w-[min(42%,440px)]"} min-h-0 shrink-0 border-b border-border-subtle bg-bg-card transition-[width] md:border-b-0 md:border-r`}
            >
              {conversationCollapsed ? (
                <button
                  type="button"
                  onClick={toggleConversation}
                  className="hidden w-14 items-start justify-center pt-5 text-sm text-text-muted hover:text-text-primary md:flex"
                  aria-label="Expand Jarvis conversation"
                  title="Expand Jarvis conversation"
                >
                  J
                </button>
              ) : (
                <div className="flex min-h-0 flex-1 px-6 py-8 md:px-8 md:py-10">
                  <AssistantConversation />
                </div>
              )}
            </aside>
            <main className={`${conversationCollapsed ? "flex" : "hidden md:flex"} min-h-0 min-w-0 flex-1`}>
              <SidePanel workspace={location.pathname === "/" ? null : <Outlet />} />
            </main>
          </div>
        </ConversationSpineProvider>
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

function SidePanel({ workspace }: { workspace: ReactNode }) {
  const { panelSet, idleViews } = useConversationSpine();
  const views = panelSet.length > 0 ? panelSet : idleViews;

  // The URL owns the right zone: a module route is a Workspace deep-link and
  // keeps the zone until you navigate away; `/` shows the Panel Set (or idle).
  // The Panel Set is ephemeral and never overrides an active Workspace.
  if (workspace) {
    return (
      <aside className="flex min-w-0 flex-1 bg-bg-rail">{workspace}</aside>
    );
  }

  if (views.length === 0) {
    return (
      <aside className="flex min-w-0 flex-1 bg-bg-rail">
        <p className="m-auto px-6 py-8 text-sm text-text-dim">
          Ask Jarvis to bring something into view.
        </p>
      </aside>
    );
  }

  return (
    <aside className="flex min-w-0 flex-1 bg-bg-rail">
      <PanelSet views={views} />
    </aside>
  );
}
