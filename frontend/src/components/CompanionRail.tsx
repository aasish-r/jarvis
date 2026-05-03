import { useCallback, useState } from "react";
import { useLocation } from "react-router-dom";
import { useRailWidgets } from "../hooks/useRailWidgets";
import { useSettings } from "../hooks/useSettings";
import type { PageId } from "../types/api";
import { JarvisTasksRail } from "./JarvisTasksRail";
import { RailEditMode } from "./RailEditMode";
import { RailWidget } from "./RailWidget";

const PATH_TO_PAGE: Record<string, PageId> = {
  "/": "today",
  "/journal": "journal",
  "/goals": "goals",
  "/progress": "progress",
  "/weekly-summary": "weekly_summary",
  "/tasks": "tasks",
};

export function CompanionRail() {
  const location = useLocation();
  const pageId = PATH_TO_PAGE[location.pathname] ?? "today";
  const { settings, update } = useSettings();
  const { visibleWidgets, availableWidgets, isCollapsed } = useRailWidgets(
    pageId,
    settings,
  );
  const [editing, setEditing] = useState(false);
  const [railWidth, setRailWidth] = useState(260);
  const [resizing, setResizing] = useState(false);

  async function toggleCollapse() {
    await update({
      rail_collapsed_by_page: {
        ...settings?.rail_collapsed_by_page,
        [pageId]: !isCollapsed,
      },
    });
  }

  const handleMouseDown = useCallback(
    (e: React.MouseEvent) => {
      e.preventDefault();
      setResizing(true);
      const startX = e.clientX;
      const startWidth = railWidth;

      function handleMouseMove(ev: MouseEvent) {
        const delta = startX - ev.clientX;
        const newWidth = Math.min(400, Math.max(200, startWidth + delta));
        setRailWidth(newWidth);
      }

      function handleMouseUp() {
        setResizing(false);
        document.removeEventListener("mousemove", handleMouseMove);
        document.removeEventListener("mouseup", handleMouseUp);
      }

      document.addEventListener("mousemove", handleMouseMove);
      document.addEventListener("mouseup", handleMouseUp);
    },
    [railWidth],
  );

  if (isCollapsed) {
    return (
      <button
        onClick={toggleCollapse}
        className="w-4 shrink-0 border-l border-border-subtle bg-bg-rail flex items-center justify-center hover:bg-bg-chip"
        aria-label="Expand companion rail"
      >
        <span className="text-text-dim text-[10px]">‹</span>
      </button>
    );
  }

  return (
    <aside
      className={`shrink-0 border-t md:border-t-0 md:border-l border-border-subtle bg-bg-rail md:min-h-[calc(100vh-56px)] flex flex-col relative w-full`}
      style={{ maxWidth: `${railWidth}px` }}
    >
      {/* Resize handle */}
      <div
        onMouseDown={handleMouseDown}
        className={`hidden md:block absolute left-0 top-0 bottom-0 w-1 cursor-col-resize hover:bg-accent-gold-pale transition-colors ${resizing ? "bg-accent-gold-pale" : ""}`}
      />

      {/* Mobile header */}
      <button
        onClick={toggleCollapse}
        className="md:hidden px-6 py-3 text-left text-xs text-text-dim"
      >
        Jarvis notices — tap to {isCollapsed ? "expand" : "collapse"}
      </button>

      <div
        className={`${isCollapsed ? "hidden md:flex" : "flex"} flex-1 flex-col`}
      >
        {pageId === "tasks" ? (
          <JarvisTasksRail />
        ) : (
          <>
            <div className="flex-1 overflow-y-auto px-6 py-6 space-y-5">
              {editing ? (
                <RailEditMode
                  enabledWidgets={visibleWidgets}
                  availableWidgets={availableWidgets}
                  onReorder={(widgets) => update({ enabled_widgets: widgets })}
                  onRemove={(id) => {
                    const next = (settings?.enabled_widgets ?? []).filter(
                      (w) => w !== id,
                    );
                    update({ enabled_widgets: next });
                  }}
                  onAdd={(id) => {
                    const next = [...(settings?.enabled_widgets ?? []), id];
                    update({ enabled_widgets: next });
                  }}
                  onDone={() => setEditing(false)}
                />
              ) : (
                visibleWidgets.map((id) => (
                  <RailWidget key={id} widgetId={id} />
                ))
              )}
            </div>
            <div className="px-6 py-4 border-t border-border-subtle">
              {!editing && (
                <button
                  onClick={() => setEditing(true)}
                  className="text-xs text-text-dim hover:text-text-primary flex items-center gap-1"
                >
                  <span>⚙</span> Manage widgets
                </button>
              )}
            </div>
          </>
        )}
      </div>
    </aside>
  );
}
