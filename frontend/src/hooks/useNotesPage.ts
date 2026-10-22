import { useMemo, useRef, useState } from "react";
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
 * Page orchestration for the Notes surface: list selection, filters, the
 * editor / list popovers and every write, behind one pending/error guard.
 */
export function useNotesPage() {
  const { data: lists = [], isLoading: listsLoading } = useNoteLists();
  const { data: tagVocabulary = [] } = useNoteTags();
  const [selectedListId, setSelectedListId] = useState<string | null>(null);
  const [favouritesOnly, setFavouritesOnly] = useState(false);
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [editor, setEditor] = useState<
    { mode: "new" } | { mode: "edit"; note: Note } | null
  >(null);
  const [newListOpen, setNewListOpen] = useState(false);
  const [listSettingsOpen, setListSettingsOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const editorAnchorRef = useRef<HTMLElement | null>(null);
  const newListAnchorRef = useRef<HTMLElement | null>(null);
  const listAnchorRef = useRef<HTMLElement | null>(null);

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

  async function run(action: () => Promise<void>) {
    setPending(true);
    setError(null);
    try {
      await action();
    } catch {
      setError("That didn’t save. Try again.");
    } finally {
      setPending(false);
    }
  }

  function openNewNote(event: React.MouseEvent<HTMLButtonElement>) {
    editorAnchorRef.current = event.currentTarget;
    setEditor({ mode: "new" });
  }

  function openEditNote(
    event: React.MouseEvent<HTMLButtonElement>,
    note: Note,
  ) {
    editorAnchorRef.current = event.currentTarget;
    setEditor({ mode: "edit", note });
  }

  function openNewList(event: React.MouseEvent<HTMLButtonElement>) {
    newListAnchorRef.current = event.currentTarget;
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
    setEditor(null);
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
      if (editor?.mode === "edit") {
        await updateNote({ id: editor.note.id, data: values });
      } else {
        await createNote(values);
      }
      setEditor(null);
    });
  }

  function deleteCurrentNote() {
    return run(async () => {
      if (editor?.mode !== "edit") return;
      await deleteNote(editor.note.id);
      setEditor(null);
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
    editor,
    newListOpen,
    listSettingsOpen,
    error,
    pending,
    tasks,
    editorAnchorRef,
    newListAnchorRef,
    listAnchorRef,
    openNewNote,
    openEditNote,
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
    deleteCurrentNote,
    linkTaskToList,
    unlinkTaskFromList,
    saveListSettings,
    removeSelectedList,
  };
}
