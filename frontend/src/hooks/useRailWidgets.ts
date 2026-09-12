import { useMemo } from "react";
import { PAGE_META } from "../lib/pages";
import type { PageId } from "../types/api";
import type { UserSettings } from "../types/settings";

export function useRailWidgets(pageId: PageId, settings: UserSettings | null) {
  const visibleWidgets = useMemo(() => {
    const page = PAGE_META[pageId];
    if (!page) return [];
    if (!settings) return page.defaultRailWidgets;

    const enabled = new Set(settings.enabled_widgets);
    const defaults = page.defaultRailWidgets;
    const merged = [
      ...settings.enabled_widgets.filter((w) =>
        page.supportedWidgets.includes(w),
      ),
      ...defaults.filter((w) => !enabled.has(w)),
    ];
    return merged;
  }, [pageId, settings]);

  const availableWidgets = useMemo(() => {
    const page = PAGE_META[pageId];
    if (!page) return [];
    if (!settings) return [];

    const visible = new Set(visibleWidgets);
    return page.supportedWidgets.filter((w) => !visible.has(w));
  }, [pageId, settings, visibleWidgets]);

  const isCollapsed = settings?.rail_collapsed_by_page[pageId] ?? false;

  return { visibleWidgets, availableWidgets, isCollapsed };
}
