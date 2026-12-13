import { useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { restoreNote } from "../api/notes";
import { queryKeys } from "../lib/queryKeys";
import { useToast } from "../ui";
import type { Note, NoteFilters } from "../types/notes";
import {
  useNoteLists,
  useNoteMutations,
  useNoteTags,
  useNotes,
} from "./useNotes";
import { useOpenTasks } from "./useOpenTasks";

export interface NoteFormValues {
  list_id: string;
  title: string;
  body: string;
  url: string;
  is_favourite: boolean;
  tags: string[];
}

export interface ListFormValues {
  name: string;
  description: string;
}

/**
 * What to tell the owner when a write fails: the server's own reason when it
 * gave one (a 400 such as "tags must be at most 50 characters"), otherwise the
 * plain fallback.
 */
function errorMessageOf(err: unknown): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } })
    ?.response?.data?.detail;
  return typeof detail === "string" && detail.trim()
    ? `That didn’t save: ${detail}.`
    : "That didn’t save. Try again.";
}

/**
 * Page orchestration for the Notes surface: list selection, filters, the
 * editor / list popovers and every write, behind one pending/error guard.
 */
export function useNotesPage() {
  const { data: lists = [], isLoading: listsLoading } = useNoteLists();
  const { data: tagVocabulary = [] } = useNoteTags();
  const [selectedListId, setSelectedListId] = useState<string | null>(null);
  const [favouritesOnly, setFavouritesOnly] = useState(false);
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [editorOpen, setEditorOpen] = useState(false);
  const [detailNote, setDetailNote] = useState<Note | null>(null);
  const [newListOpen, setNewListOpen] = useState(false);
  const [listSettingsOpen, setListSettingsOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const editorAnchorRef = useRef<HTMLElement | null>(null);
  const newListAnchorRef = useRef<HTMLElement | null>(null);
  const listAnchorRef = useRef<HTMLElement | null>(null);

  const queryClient = useQueryClient();
  const toast = useToast();
  const { tasks } = useOpenTasks();
  const {
    createList,
    updateList,
    deleteList,
    createNote,
    updateNote,
    deleteNote,
    linkTask,
    unlinkTask,
  } = useNoteMutations();

  // The rail selection is user intent; the effective list falls back to the
  // first list when nothing is selected or the selected list was deleted.
  const selectedList = useMemo(() => {
    if (!selectedListId) return lists[0] ?? null;
    return lists.find((list) => list.id === selectedListId) ?? lists[0] ?? null;
  }, [lists, selectedListId]);
  const activeListId = selectedList?.id ?? null;

  const filters = useMemo<NoteFilters>(
    () => ({
      ...(activeListId ? { list_id: activeListId } : {}),
      ...(favouritesOnly ? { favourites_only: true } : {}),
      ...(selectedTags.length > 0 ? { tags: selectedTags } : {}),
    }),
    [activeListId, favouritesOnly, selectedTags],
  );

  const { data: notes = [], isLoading: notesLoading } = useNotes(filters);
  const starred = notes.filter((note) => note.is_favourite).length;

  async function run(action: () => Promise<void>): Promise<boolean> {
    setPending(true);
    setError(null);
    try {
      await action();
      return true;
    } catch (err) {
      setError(errorMessageOf(err));
      return false;
    } finally {
      setPending(false);
    }
  }

  function openNewNote(event: React.MouseEvent<HTMLButtonElement>) {
    editorAnchorRef.current = event.currentTarget;
    setEditorOpen(true);
  }

  function openNoteDetail(note: Note) {
    setDetailNote(note);
  }

  function closeNoteDetail() {
    setDetailNote(null);
  }

  /**
   * Comment writes refresh the thread imperatively and declare the `comments`
   * effect (unmapped by the client), so the note list — whose cards show the
   * comment count — is refreshed by hand when a comment lands.
   */
  function refreshNotes() {
    void queryClient.invalidateQueries({ queryKey: queryKeys.notes.list() });
  }

  /** Opens the new-list form anchored to `anchor` (the list switcher). */
  function openNewList(anchor: HTMLElement | null) {
    newListAnchorRef.current = anchor;
    setNewListOpen(true);
  }

  function openListSettings(event: React.MouseEvent<HTMLButtonElement>) {
    listAnchorRef.current = event.currentTarget;
    setListSettingsOpen(true);
  }

  function selectList(id: string) {
    setSelectedListId(id);
  }

  function toggleFavouritesOnly() {
    setFavouritesOnly((value) => !value);
  }

  function toggleTagFilter(tag: string) {
    setSelectedTags((current) => {
      const key = tag.toLowerCase();
      const exists = current.some((item) => item.toLowerCase() === key);
      return exists
        ? current.filter((item) => item.toLowerCase() !== key)
        : [...current, tag];
    });
  }

  function clearTagFilter() {
    setSelectedTags([]);
  }

  function closeEditor() {
    setEditorOpen(false);
  }

  function closeNewList() {
    setNewListOpen(false);
  }

  function closeListSettings() {
    setListSettingsOpen(false);
  }

  function toggleFavourite(note: Note) {
    return run(async () => {
      await updateNote({
        id: note.id,
        data: { is_favourite: !note.is_favourite },
      });
    });
  }

  function saveNewList(values: ListFormValues) {
    return run(async () => {
      const created = await createList(values);
      setNewListOpen(false);
      if (created) setSelectedListId(created.id);
    });
  }

  function saveNote(values: NoteFormValues) {
    return run(async () => {
      await createNote(values);
      setEditorOpen(false);
    });
  }

  /**
   * Edit and delete from the note detail. The detail keeps its own copy of the
   * note so a save is reflected immediately instead of waiting for the list
   * query to refetch; both this copy and the list reconcile from the same API
   * response (the server declares the `notes` data effect).
   */
  function saveDetailNote(values: NoteFormValues) {
    const current = detailNote;
    if (!current) return Promise.resolve(false);
    return run(async () => {
      const updated = await updateNote({ id: current.id, data: values });
      setDetailNote((note) =>
        note && note.id === current.id ? updated : note,
      );
    });
  }

  function deleteDetailNote() {
    const current = detailNote;
    if (!current) return Promise.resolve(false);
    return run(async () => {
      await deleteNote(current.id);
      setDetailNote((note) => (note && note.id === current.id ? null : note));
      // A soft delete: no confirmation, Undo brings the note back with its
      // comments and attachments (#576).
      toast({
        message: `Deleted “${current.title}”.`,
        actionLabel: "Undo",
        onAction: () => {
          restoreNote(current.id)
            .catch(() =>
              toast({
                tone: "danger",
                message: `Couldn’t bring “${current.title}” back. Try again.`,
              }),
            )
            .finally(refreshNotes);
        },
      });
    });
  }

  function linkTaskToList(taskId: string) {
    if (!selectedList) return Promise.resolve();
    return run(async () => {
      await linkTask({ listId: selectedList.id, taskId });
    });
  }

  function unlinkTaskFromList(taskId: string) {
    if (!selectedList) return Promise.resolve();
    return run(async () => {
      await unlinkTask({ listId: selectedList.id, taskId });
    });
  }

  function saveListSettings(values: ListFormValues) {
    if (!selectedList) return Promise.resolve();
    return run(async () => {
      await updateList({ id: selectedList.id, data: values });
      setListSettingsOpen(false);
    });
  }

  function removeSelectedList() {
    if (!selectedList) return Promise.resolve();
    return run(async () => {
      await deleteList(selectedList.id);
      setListSettingsOpen(false);
      setSelectedListId(null);
    });
  }

  return {
    lists,
    listsLoading,
    tagVocabulary,
    selectedList,
    activeListId,
    notes,
    notesLoading,
    starred,
    favouritesOnly,
    selectedTags,
    editorOpen,
    detailNote,
    newListOpen,
    listSettingsOpen,
    error,
    pending,
    tasks,
    editorAnchorRef,
    newListAnchorRef,
    listAnchorRef,
    openNewNote,
    openNoteDetail,
    closeNoteDetail,
    refreshNotes,
    openNewList,
    openListSettings,
    selectList,
    toggleFavouritesOnly,
    toggleTagFilter,
    clearTagFilter,
    closeEditor,
    closeNewList,
    closeListSettings,
    toggleFavourite,
    saveNewList,
    saveNote,
    saveDetailNote,
    deleteDetailNote,
    linkTaskToList,
    unlinkTaskFromList,
    saveListSettings,
    removeSelectedList,
  };
}
