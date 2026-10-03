import { useMutation, useQuery } from "@tanstack/react-query";
import {
  createNote,
  createNoteList,
  deleteNote,
  deleteNoteList,
  getTags,
  linkNoteListTask,
  listNoteLists,
  listNotes,
  unlinkNoteListTask,
  updateNote,
  updateNoteList,
} from "../api/notes";
import { queryKeys } from "../lib/queryKeys";
import type {
  NoteCreate,
  NoteFilters,
  NoteListCreate,
  NoteListUpdate,
  NoteUpdate,
} from "../types/notes";

const LISTS_KEY = queryKeys.notes.lists();

export function useNoteLists() {
  return useQuery({
    queryKey: LISTS_KEY,
    queryFn: listNoteLists,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
  });
}

export function useNoteTags() {
  return useQuery({
    queryKey: queryKeys.notes.tags(),
    queryFn: getTags,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
  });
}

export function useNotes(filters: NoteFilters = {}) {
  return useQuery({
    queryKey: queryKeys.notes.list(filters),
    queryFn: () => listNotes(filters),
    staleTime: 60_000,
    refetchOnWindowFocus: true,
  });
}

/**
 * Every write on the notes surface. Cache invalidation is declared by the
 * server (`X-Data-Effects: notes` → `EFFECT_RESOURCES.notes`) and reconciled by
 * the api client; call sites only await the mutation.
 */
export function useNoteMutations() {
  const createList = useMutation({
    mutationFn: (data: NoteListCreate) => createNoteList(data),
  });
  const updateList = useMutation({
    mutationFn: ({ id, data }: { id: string; data: NoteListUpdate }) =>
      updateNoteList(id, data),
  });
  const deleteList = useMutation({
    mutationFn: (id: string) => deleteNoteList(id),
  });
  const addNote = useMutation({
    mutationFn: (data: NoteCreate) => createNote(data),
  });
  const editNote = useMutation({
    mutationFn: ({ id, data }: { id: string; data: NoteUpdate }) =>
      updateNote(id, data),
  });
  const removeNote = useMutation({
    mutationFn: (id: string) => deleteNote(id),
  });
  const linkTask = useMutation({
    mutationFn: ({ listId, taskId }: { listId: string; taskId: string }) =>
      linkNoteListTask(listId, taskId),
  });
  const unlinkTask = useMutation({
    mutationFn: ({ listId, taskId }: { listId: string; taskId: string }) =>
      unlinkNoteListTask(listId, taskId),
  });

  return {
    createList: createList.mutateAsync,
    updateList: updateList.mutateAsync,
    deleteList: deleteList.mutateAsync,
    createNote: addNote.mutateAsync,
    updateNote: editNote.mutateAsync,
    deleteNote: removeNote.mutateAsync,
    linkTask: linkTask.mutateAsync,
    unlinkTask: unlinkTask.mutateAsync,
  };
}
