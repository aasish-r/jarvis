import { useMemo, useRef, useState } from "react";
import type { Idea, IdeaFilters } from "../types/ideas";
import { useIdeaLists, useIdeaMutations, useIdeas } from "./useIdeas";
import { useOpenTasks } from "./useOpenTasks";

export interface IdeaFormValues {
  list_id: string;
  title: string;
  note: string;
  url: string;
  is_favourite: boolean;
}

export interface ListFormValues {
  name: string;
  description: string;
}

/**
 * Page orchestration for the Ideas surface: list selection, filters, the
 * editor / list popovers and every write, behind one pending/error guard.
 */
export function useIdeasPage() {
  const { data: lists = [], isLoading: listsLoading } = useIdeaLists();
  const [selectedListId, setSelectedListId] = useState<string | null>(null);
  const [favouritesOnly, setFavouritesOnly] = useState(false);
  const [editor, setEditor] = useState<
    { mode: "new" } | { mode: "edit"; idea: Idea } | null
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
    createIdea,
    updateIdea,
    deleteIdea,
    linkTask,
    unlinkTask,
  } = useIdeaMutations();

  // The rail selection is user intent; the effective list falls back to the
  // first list when nothing is selected or the selected list was deleted.
  const selectedList = useMemo(() => {
    if (!selectedListId) return lists[0] ?? null;
    return lists.find((list) => list.id === selectedListId) ?? lists[0] ?? null;
  }, [lists, selectedListId]);
  const activeListId = selectedList?.id ?? null;

  const filters = useMemo<IdeaFilters>(
    () => ({
      ...(activeListId ? { list_id: activeListId } : {}),
      ...(favouritesOnly ? { favourites_only: true } : {}),
    }),
    [activeListId, favouritesOnly],
  );

  const { data: ideas = [], isLoading: ideasLoading } = useIdeas(filters);
  const starred = ideas.filter((idea) => idea.is_favourite).length;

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

  function openNewIdea(event: React.MouseEvent<HTMLButtonElement>) {
    editorAnchorRef.current = event.currentTarget;
    setEditor({ mode: "new" });
  }

  function openEditIdea(
    event: React.MouseEvent<HTMLButtonElement>,
    idea: Idea,
  ) {
    editorAnchorRef.current = event.currentTarget;
    setEditor({ mode: "edit", idea });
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

  function closeEditor() {
    setEditor(null);
  }

  function closeNewList() {
    setNewListOpen(false);
  }

  function closeListSettings() {
    setListSettingsOpen(false);
  }

  function toggleFavourite(idea: Idea) {
    return run(async () => {
      await updateIdea({
        id: idea.id,
        data: { is_favourite: !idea.is_favourite },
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

  function saveIdea(values: IdeaFormValues) {
    return run(async () => {
      if (editor?.mode === "edit") {
        await updateIdea({ id: editor.idea.id, data: values });
      } else {
        await createIdea(values);
      }
      setEditor(null);
    });
  }

  function deleteCurrentIdea() {
    return run(async () => {
      if (editor?.mode !== "edit") return;
      await deleteIdea(editor.idea.id);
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
    selectedList,
    activeListId,
    ideas,
    ideasLoading,
    starred,
    favouritesOnly,
    editor,
    newListOpen,
    listSettingsOpen,
    error,
    pending,
    tasks,
    editorAnchorRef,
    newListAnchorRef,
    listAnchorRef,
    openNewIdea,
    openEditIdea,
    openNewList,
    openListSettings,
    selectList,
    toggleFavouritesOnly,
    closeEditor,
    closeNewList,
    closeListSettings,
    toggleFavourite,
    saveNewList,
    saveIdea,
    deleteCurrentIdea,
    linkTaskToList,
    unlinkTaskFromList,
    saveListSettings,
    removeSelectedList,
  };
}
