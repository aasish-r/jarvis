import { useState } from "react";
import {
  Banner,
  Button,
  ChipButton,
  Divider,
  EmptyState,
  Field,
  Heading,
  IconButton,
  Input,
  LoadingText,
  Popover,
  SectionLabel,
  Text,
} from "../ui";
import { NoteDetailModal } from "../components/NoteDetailModal";
import { NoteEditor } from "../components/NoteEditor";
import {
  LinkedTaskChip,
  NotesListSwitcher,
} from "../components/NotesListSwitcher";
import { NotesView } from "../components/NotesView";
import { useNotesPage, type NoteFormValues } from "../hooks/useNotesPage";
import type { NoteList, NoteTag } from "../types/notes";
import type { TaskSummaryOut } from "../types/planner";

function subtitleFor(list: NoteList, starred: number): string {
  const count = list.note_count === 1 ? "note" : "notes";
  const linked = (list.linked_tasks ?? []).map((task) => task.title).join(", ");
  const link = linked ? `linked to ${linked}` : "not linked to a task";
  return `${list.note_count} ${count} · ${starred} starred · ${link}`;
}

function NewListPopover({
  onSave,
  onCancel,
  pending,
}: {
  onSave: (values: { name: string; description: string }) => void;
  onCancel: () => void;
  pending: boolean;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const canSave = name.trim().length > 0 && !pending;

  return (
    <div className="w-full min-w-0 space-y-3">
      <Heading variant="rail">New list</Heading>
      <Field label="Name">
        <Input
          value={name}
          onChange={(event) => setName(event.target.value)}
          autoFocus
        />
      </Field>
      <Field label="Description (optional)">
        <Input
          value={description}
          onChange={(event) => setDescription(event.target.value)}
        />
      </Field>
      <div className="flex justify-end gap-2 pt-1">
        <Button variant="ghost" size="sm" onClick={onCancel} disabled={pending}>
          Cancel
        </Button>
        <Button
          variant="gold"
          size="sm"
          loading={pending}
          disabled={!canSave}
          onClick={() =>
            onSave({ name: name.trim(), description: description.trim() })
          }
        >
          Create
        </Button>
      </div>
    </div>
  );
}

/**
 * The new-note popover. Escape or a click outside keeps a half-written note
 * instead of discarding it: with unsaved changes it stays open and says what to
 * do; Cancel is the explicit way out (#576). Its dirty state lives here, so it
 * starts clean each time the popover opens.
 */
function NewNotePopover({
  anchorRef,
  lists,
  tagVocabulary,
  defaultListId,
  pending,
  onClose,
  onSave,
}: {
  anchorRef: React.RefObject<HTMLElement | null>;
  lists: NoteList[];
  tagVocabulary: NoteTag[];
  defaultListId: string | null;
  pending: boolean;
  onClose: () => void;
  onSave: (values: NoteFormValues) => void;
}) {
  const [dirty, setDirty] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  return (
    <Popover
      open
      onClose={() => {
        if (dirty) {
          setNotice(
            "You have unsaved changes. Save the note, or choose Cancel.",
          );
          return;
        }
        onClose();
      }}
      anchorRef={anchorRef}
      align="end"
      width={320}
      role="dialog"
      padded={false}
      className="p-4"
    >
      <NoteEditor
        note={null}
        lists={lists}
        tagVocabulary={tagVocabulary}
        defaultListId={defaultListId}
        pending={pending}
        notice={notice}
        onDirtyChange={setDirty}
        onCancel={onClose}
        onSave={onSave}
      />
    </Popover>
  );
}

function ListSettingsPopover({
  list,
  tasks,
  onSave,
  onDelete,
  onLink,
  onUnlink,
  onClose,
  pending,
}: {
  list: NoteList;
  tasks: TaskSummaryOut[];
  onSave: (values: { name: string; description: string }) => void;
  onDelete: () => void;
  onLink: (taskId: string) => void;
  onUnlink: (taskId: string) => void;
  onClose: () => void;
  pending: boolean;
}) {
  const [name, setName] = useState(list.name);
  const [description, setDescription] = useState(list.description ?? "");
  const [query, setQuery] = useState("");
  const linked = list.linked_tasks ?? [];
  const linkedIds = new Set(linked.map((task) => task.id));
  const needle = query.trim().toLowerCase();
  const results = tasks
    .filter(
      (task) =>
        !linkedIds.has(task.id) &&
        (needle.length === 0 || task.title.toLowerCase().includes(needle)),
    )
    .slice(0, 5);

  return (
    <div className="w-full min-w-0 space-y-3">
      <Heading variant="rail">{list.name}</Heading>
      <Field label="Name">
        <Input value={name} onChange={(event) => setName(event.target.value)} />
      </Field>
      <Field label="Description">
        <Input
          value={description}
          onChange={(event) => setDescription(event.target.value)}
        />
      </Field>
      <Divider />
      <SectionLabel>Linked to</SectionLabel>
      {linked.length === 0 ? (
        <Text variant="muted">Not linked to a task yet.</Text>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {linked.map((task) => (
            <Button
              key={task.id}
              variant="gold-outline"
              size="sm"
              aria-label={`Unlink ${task.title}`}
              className="max-w-full [overflow-wrap:anywhere]"
              onClick={() => onUnlink(task.id)}
            >
              ↳ {task.title} <span aria-hidden="true">×</span>
            </Button>
          ))}
        </div>
      )}
      <Field label="Link another task">
        <Input
          placeholder="Search tasks…"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
      </Field>
      {results.length > 0 ? (
        <div className="divide-y divide-border-subtle rounded-md border border-border-subtle">
          {results.map((task) => (
            <Button
              key={task.id}
              variant="text"
              size="sm"
              fullWidth
              className="justify-start py-2"
              onClick={() => onLink(task.id)}
            >
              ↳ {task.title}
            </Button>
          ))}
        </div>
      ) : null}
      <Text variant="muted">
        A task can carry more than one list, and a list more than one task.
      </Text>
      <div className="flex items-center gap-2 pt-1">
        <Button
          variant="danger"
          size="sm"
          onClick={onDelete}
          disabled={pending}
          className="mr-auto"
        >
          Delete list
        </Button>
        <Button variant="ghost" size="sm" onClick={onClose} disabled={pending}>
          Close
        </Button>
        <Button
          variant="gold"
          size="sm"
          loading={pending}
          disabled={pending || name.trim().length === 0}
          onClick={() =>
            onSave({ name: name.trim(), description: description.trim() })
          }
        >
          Done
        </Button>
      </div>
    </div>
  );
}

/**
 * The `/notes` workspace host. The note cards, the detail and the editor are
 * the shared Notes renderer/detail/editor (`components/NotesView.tsx`,
 * `components/NoteDetailModal.tsx`, `components/NoteEditor.tsx`) — the same
 * renderer the `notes.list` Pane draws; this file owns only the page chrome
 * (list rail, filters, and the popovers' list settings).
 */
export function Notes() {
  const {
    lists,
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
  } = useNotesPage();

  return (
    <div className="@container flex h-full min-h-0 flex-col">
      <section className="flex min-h-0 min-w-0 flex-1 flex-col bg-bg-page">
        {error ? (
          <div className="px-6 pt-4">
            <Banner tone="danger">{error}</Banner>
          </div>
        ) : null}
        <div className="flex items-start justify-between gap-3 border-b border-border-subtle px-6 py-5">
          <div className="min-w-0">
            <NotesListSwitcher
              lists={lists}
              selectedList={selectedList}
              onSelect={selectList}
              onNewList={openNewList}
            />
            {selectedList ? (
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <Text variant="muted">
                  {subtitleFor(selectedList, starred)}
                </Text>
                <LinkedTaskChip list={selectedList} />
              </div>
            ) : null}
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {selectedList ? (
              <IconButton label="Edit list" onClick={openListSettings}>
                ⋯
              </IconButton>
            ) : null}
            <Button
              variant="primary"
              size="sm"
              disabled={!selectedList}
              onClick={openNewNote}
            >
              + New note
            </Button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 px-6 py-3">
          <Button
            variant={favouritesOnly ? "gold" : "ghost"}
            size="sm"
            aria-pressed={favouritesOnly}
            onClick={toggleFavouritesOnly}
          >
            <span aria-hidden="true">★</span> Favourites only
          </Button>
          {selectedTags.map((tag) => (
            <ChipButton
              key={tag}
              active
              aria-label={`Clear tag filter ${tag}`}
              onClick={() => toggleTagFilter(tag)}
            >
              #{tag} ×
            </ChipButton>
          ))}
          {selectedTags.length > 0 ? (
            <Button variant="ghost" size="sm" onClick={clearTagFilter}>
              Clear tags
            </Button>
          ) : null}
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-6 pb-6">
          {!selectedList ? (
            <EmptyState>
              Choose a list, or create one to start collecting notes.
            </EmptyState>
          ) : notesLoading ? (
            <LoadingText />
          ) : notes.length === 0 ? (
            <EmptyState>
              {selectedTags.length > 0
                ? `No notes tagged ${selectedTags
                    .map((tag) => `#${tag}`)
                    .join(" and ")}.`
                : favouritesOnly
                  ? "No favourites in this list yet."
                  : "No notes in this list yet."}
            </EmptyState>
          ) : (
            <NotesView
              notes={notes}
              selectedTags={selectedTags}
              onToggleTag={toggleTagFilter}
              onToggleFavourite={(note) => void toggleFavourite(note)}
              onOpen={openNoteDetail}
            />
          )}
        </div>
      </section>

      <Popover
        open={newListOpen}
        onClose={closeNewList}
        anchorRef={newListAnchorRef}
        width={320}
        role="dialog"
        padded={false}
        className="p-4"
      >
        <NewListPopover
          pending={pending}
          onCancel={closeNewList}
          onSave={saveNewList}
        />
      </Popover>

      {selectedList ? (
        <Popover
          open={listSettingsOpen}
          onClose={closeListSettings}
          anchorRef={listAnchorRef}
          align="end"
          width={320}
          role="dialog"
          padded={false}
          className="p-4"
        >
          <ListSettingsPopover
            key={selectedList.id}
            list={selectedList}
            tasks={tasks}
            pending={pending}
            onClose={closeListSettings}
            onLink={linkTaskToList}
            onUnlink={unlinkTaskFromList}
            onSave={saveListSettings}
            onDelete={removeSelectedList}
          />
        </Popover>
      ) : null}

      {editorOpen ? (
        <NewNotePopover
          anchorRef={editorAnchorRef}
          lists={lists}
          tagVocabulary={tagVocabulary}
          defaultListId={activeListId}
          pending={pending}
          onClose={closeEditor}
          onSave={saveNote}
        />
      ) : null}

      {detailNote ? (
        <NoteDetailModal
          note={detailNote}
          lists={lists}
          tagVocabulary={tagVocabulary}
          pending={pending}
          error={error}
          onClose={closeNoteDetail}
          onCommentsChanged={refreshNotes}
          onSave={saveDetailNote}
          onDelete={deleteDetailNote}
        />
      ) : null}
    </div>
  );
}
