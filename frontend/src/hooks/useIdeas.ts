import { useMutation, useQuery } from "@tanstack/react-query";
import {
  createIdea,
  createIdeaList,
  deleteIdea,
  deleteIdeaList,
  linkIdeaListTask,
  listIdeaLists,
  listIdeas,
  unlinkIdeaListTask,
  updateIdea,
  updateIdeaList,
} from "../api/ideas";
import type {
  IdeaCreate,
  IdeaFilters,
  IdeaListCreate,
  IdeaListUpdate,
  IdeaUpdate,
} from "../types/ideas";

const LISTS_KEY = ["ideaLists"] as const;

export function useIdeaLists() {
  return useQuery({
    queryKey: LISTS_KEY,
    queryFn: listIdeaLists,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
  });
}

export function useIdeas(filters: IdeaFilters = {}) {
  return useQuery({
    queryKey: ["ideas", filters],
    queryFn: () => listIdeas(filters),
    staleTime: 60_000,
    refetchOnWindowFocus: true,
  });
}

/**
 * Every write on the ideas surface. Cache invalidation is declared by the
 * server (`X-Data-Effects: ideas` → `EFFECT_RESOURCES.ideas`) and reconciled by
 * the api client; call sites only await the mutation.
 */
export function useIdeaMutations() {
  const createList = useMutation({
    mutationFn: (data: IdeaListCreate) => createIdeaList(data),
  });
  const updateList = useMutation({
    mutationFn: ({ id, data }: { id: string; data: IdeaListUpdate }) =>
      updateIdeaList(id, data),
  });
  const deleteList = useMutation({
    mutationFn: (id: string) => deleteIdeaList(id),
  });
  const addIdea = useMutation({
    mutationFn: (data: IdeaCreate) => createIdea(data),
  });
  const editIdea = useMutation({
    mutationFn: ({ id, data }: { id: string; data: IdeaUpdate }) =>
      updateIdea(id, data),
  });
  const removeIdea = useMutation({
    mutationFn: (id: string) => deleteIdea(id),
  });
  const linkTask = useMutation({
    mutationFn: ({ listId, taskId }: { listId: string; taskId: string }) =>
      linkIdeaListTask(listId, taskId),
  });
  const unlinkTask = useMutation({
    mutationFn: ({ listId, taskId }: { listId: string; taskId: string }) =>
      unlinkIdeaListTask(listId, taskId),
  });

  return {
    createList: createList.mutateAsync,
    updateList: updateList.mutateAsync,
    deleteList: deleteList.mutateAsync,
    createIdea: addIdea.mutateAsync,
    updateIdea: editIdea.mutateAsync,
    deleteIdea: removeIdea.mutateAsync,
    linkTask: linkTask.mutateAsync,
    unlinkTask: unlinkTask.mutateAsync,
  };
}
