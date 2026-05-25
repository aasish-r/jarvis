import type { DragEndEvent } from "@dnd-kit/core";
import { useCallback, useEffect } from "react";
import { plannerPageStore } from "../stores/plannerPageStore";

export function Planner() {
  const handleDragEnd = useCallback((event: DragEndEvent) => {
    // Stub: drag-end handling will be implemented in Plan 10-04
    void event;
  }, []);

  useEffect(() => {
    plannerPageStore.register({ onDragEnd: handleDragEnd });
    return () => plannerPageStore.clear();
  }, [handleDragEnd]);

  return (
    <div className="flex h-[calc(100vh-56px)]">
      {/* Left: Task Rail */}
      <div className="w-[240px] shrink-0 border-r border-border-subtle bg-bg-rail">
        <div className="p-4 text-xs text-text-muted">Task Rail</div>
      </div>

      {/* Center: Time Grid */}
      <div className="flex-1 min-w-0 bg-bg-page">
        <div className="p-4 text-xs text-text-muted">Time Grid</div>
      </div>

      {/* Right: Reasoning Rail */}
      <div className="w-[260px] shrink-0 border-l border-border-subtle bg-bg-rail">
        <div className="p-4 text-xs text-text-muted">Reasoning Rail</div>
      </div>
    </div>
  );
}
