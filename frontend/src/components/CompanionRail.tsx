import { useState } from "react";
import { useLocation } from "react-router-dom";
import { useRailWidgets } from "../hooks/useRailWidgets";
import { useSettings } from "../hooks/useSettings";
import type { PageId } from "../types/api";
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
  const { visibleWidgets, availableWidgets, isCollapsed } = useRailWidgets(pageId, settings);
  const [editing, setEditing] = useState(false);

  async function toggleCollapse() {
    await update({
      rail_collapsed_by_page: {
        ...settings?.rail_collapsed_by_page,
        [pageId]: !isCollapsed,
      },
    });
  }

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
    <aside className="w-full md:w-[260px] shrink-0 border-t md:border-t-0 md:border-l border-border-subtle bg-bg-rail md:min-h-[calc(100vh-56px)] flex flex-col">
      {/* Mobile header */}
      <button
        onClick={toggleCollapse}
        className="md:hidden px-6 py-3 text-left text-xs text-text-dim"
      >
        Jarvis notices — tap to {isCollapsed ? "expand" : "collapse"}
      </button>

      <div className={`${isCollapsed ? "hidden md:flex" : "flex"} flex-1 flex-col`}>
        <div className="flex-1 overflow-y-auto px-6 py-6 space-y-5">
          {editing ? (
            <RailEditMode
              enabledWidgets={visibleWidgets}
              availableWidgets={availableWidgets}
              onReorder={(widgets) => update({ enabled_widgets: widgets })}
              onRemove={(id) => {
                const next = (settings?.enabled_widgets ?? []).filter((w) => w !== id);
                update({ enabled_widgets: next });
              }}
              onAdd={(id) => {
                const next = [...(settings?.enabled_widgets ?? []), id];
                update({ enabled_widgets: next });
              }}
              onDone={() => setEditing(false)}
            />
          ) : (
            visibleWidgets.map((id) => <RailWidget key={id} widgetId={id} />)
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
      </div>
    </aside>
  );
}
