import { useMemo } from "react";
import { PAGE_META } from "../lib/pages";
import type { PageId, UserSettings } from "../types/api";

export function useRailWidgets(pageId: PageId, settings: UserSettings | null) {
  const visibleWidgets = useMemo(() => {
    const page = PAGE_META[pageId];
    if (!settings) return page.defaultRailWidgets;

    return settings.enabled_widgets.filter((w) =>
      page.supportedWidgets.includes(w),
    );
  }, [pageId, settings]);

  const availableWidgets = useMemo(() => {
    const page = PAGE_META[pageId];
    if (!settings) return [];

    return page.supportedWidgets.filter(
      (w) => !settings.enabled_widgets.includes(w),
    );
  }, [pageId, settings]);

  const isCollapsed = settings?.rail_collapsed_by_page[pageId] ?? false;

  return { visibleWidgets, availableWidgets, isCollapsed };
}
