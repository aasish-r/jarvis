import { useCallback } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { updateSettings } from "../api/settings";
import {
  addToScreens,
  hasView,
  removeFromScreens,
  SURFACE_META,
} from "../lib/surfaces";
import { queryKeys } from "../lib/queryKeys";
import type {
  SurfaceEntry,
  SurfaceName,
  SurfaceScreens,
  UserSettings,
} from "../types/settings";
import { useToast } from "../ui";
import { useSettings } from "./useSettings";

const NO_SCREENS: SurfaceScreens = [];

/**
 * The generic surface seam (#573): the views an owner added to one of their own
 * pages, stored in `UserSettings.surfaces`. Home reads `useSurface("home")`;
 * Health's "Add to Health" uses the same hook with `"health"`.
 *
 * `add` and `remove` write optimistically through `PATCH /api/settings` and
 * toast with Undo (no confirmation). Only self-fetching views are accepted by
 * the server; see `lib/surfaces.ts`.
 */
export function useSurface(name: SurfaceName) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const { settings, loading } = useSettings();
  const screens = settings?.surfaces?.[name] ?? NO_SCREENS;

  const save = useCallback(
    async (next: SurfaceScreens, previous: SurfaceScreens) => {
      const key = queryKeys.settings();
      queryClient.setQueryData<UserSettings>(key, (current) =>
        current
          ? { ...current, surfaces: { ...current.surfaces, [name]: next } }
          : current,
      );
      try {
        const updated = await updateSettings({ surfaces: { [name]: next } });
        queryClient.setQueryData(key, updated);
        return true;
      } catch {
        queryClient.setQueryData<UserSettings>(key, (current) =>
          current
            ? {
                ...current,
                surfaces: { ...current.surfaces, [name]: previous },
              }
            : current,
        );
        toast({
          message: `Couldn't change ${SURFACE_META[name].label}. Try again.`,
          tone: "danger",
        });
        return false;
      }
    },
    [queryClient, name, toast],
  );

  const add = useCallback(
    async (view: {
      view_id: string;
      title: string;
      props?: SurfaceEntry["props"];
    }) => {
      const previous = screens;
      if (hasView(previous, view.view_id)) {
        toast({
          message: `${view.title} is already on ${SURFACE_META[name].label}.`,
        });
        return;
      }
      const entry: SurfaceEntry = {
        view_id: view.view_id,
        props: view.props ?? {},
      };
      const { screens: next, screenIndex } = addToScreens(previous, entry);
      if (!(await save(next, previous))) return;
      const meta = SURFACE_META[name];
      toast({
        message: `Added ${view.title} to ${meta.label} · screen ${screenIndex + meta.firstStoredScreen}`,
        actionLabel: "Undo",
        onAction: () => void save(previous, next),
      });
    },
    [screens, name, save, toast],
  );

  const remove = useCallback(
    async (viewId: string, title: string) => {
      const previous = screens;
      const next = removeFromScreens(previous, viewId);
      if (!(await save(next, previous))) return;
      toast({
        message: `Removed ${title} from ${SURFACE_META[name].label}`,
        actionLabel: "Undo",
        onAction: () => void save(previous, next),
      });
    },
    [screens, name, save, toast],
  );

  return {
    screens,
    loading,
    add,
    remove,
    has: (viewId: string) => hasView(screens, viewId),
  };
}
