import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  clearMemories,
  forgetMemory,
  listMemories,
  putPrivateFact,
  restoreMemory,
  updateMemory,
} from "../api/memories";
import { updateSettings } from "../api/settings";
import { queryKeys } from "../lib/queryKeys";
import type {
  MemoryListResponse,
  MemoryPatch,
  PrivateFactPut,
} from "../types/memories";

const QUERY_KEY = queryKeys.memories();

/**
 * The Settings "What Jarvis knows" data. The list read carries the pause switch
 * (`enabled`) alongside the facts, so the panel and the list never disagree
 * about whether Jarvis is still learning.
 *
 * Writes rely on the server's `memory` effect declaration to invalidate this
 * key; the pause switch additionally updates the settings cache in place so the
 * toggle reflects the server's answer immediately.
 */
export function useMemories() {
  const queryClient = useQueryClient();

  const query = useQuery({
    queryKey: QUERY_KEY,
    queryFn: () => listMemories("active"),
  });

  const update = useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: MemoryPatch }) =>
      updateMemory(id, patch),
  });

  const forget = useMutation({
    mutationFn: (id: string) => forgetMemory(id),
  });

  const restore = useMutation({
    mutationFn: (id: string) => restoreMemory(id),
  });

  const replacePrivate = useMutation({
    mutationFn: (body: PrivateFactPut) => putPrivateFact(body),
  });

  const clearAll = useMutation({
    mutationFn: () => clearMemories(),
    onSuccess: () => {
      queryClient.setQueryData<MemoryListResponse>(QUERY_KEY, (old) =>
        old ? { memories: [], total: 0, enabled: old.enabled } : old,
      );
    },
  });

  const setEnabled = useMutation({
    mutationFn: (enabled: boolean) =>
      updateSettings({ memory_enabled: enabled }),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.settings(), updated);
      queryClient.setQueryData<MemoryListResponse>(QUERY_KEY, (old) =>
        old ? { ...old, enabled: updated.memory_enabled } : old,
      );
    },
  });

  const data = query.data;

  return {
    memories: data?.memories ?? [],
    total: data?.total ?? 0,
    // Optimistic before the first read: autosave is on by default.
    enabled: data?.enabled ?? true,
    loading: query.isLoading,
    isError: query.isError,
    refetch: query.refetch,
    update: (id: string, patch: MemoryPatch) =>
      update.mutateAsync({ id, patch }),
    forget: (id: string) => forget.mutateAsync(id),
    restore: (id: string) => restore.mutateAsync(id),
    replacePrivate: (body: PrivateFactPut) => replacePrivate.mutateAsync(body),
    clearAll: () => clearAll.mutateAsync(),
    setEnabled: (enabled: boolean) => setEnabled.mutateAsync(enabled),
  };
}
