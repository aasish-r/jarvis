import { useState } from "react";
import {
  Banner,
  Button,
  Card,
  Chip,
  cn,
  Divider,
  EmptyState,
  Field,
  Heading,
  IconButton,
  Input,
  LoadingText,
  Popover,
  SectionLabel,
  Select,
  Text,
  Textarea,
} from "../ui";
import { useNotesPage } from "../hooks/useNotesPage";
import type { NoteFormValues } from "../hooks/useNotesPage";
import type { Note, NoteList, NoteTag } from "../types/notes";
import type { TaskSummaryOut } from "../types/planner";

function formatDate(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

function subtitleFor(list: NoteList, starred: number): string {
  const count = list.note_count === 1 ? "note" : "notes";
  const linked = (list.linked_tasks ?? []).map((task) => task.title).join(", ");
  const link = linked ? `linked to ${linked}` : "not linked to a task";
  return `${list.note_count} ${count} · ${starred} starred · ${link}`;
}

function NoteEditor({
  note,
  lists,
  tagVocabulary,
  defaultListId,
  onSave,
  onDelete,
  onCancel,
  pending,
}: {
  note: Note | null;
  lists: NoteList[];
  tagVocabulary: NoteTag[];
  defaultListId: string | null;
  onSave: (values: NoteFormValues) => void;
  onDelete: () => void;
  onCancel: () => void;
  pending: boolean;
}) {
  const [title, setTitle] = useState(note?.title ?? "");
  const [body, setBody] = useState(note?.body ?? "");
  const [url, setUrl] = useState(note?.url ?? "");
  const [listId, setListId] = useState(note?.list_id ?? defaultListId ?? "");
  const [favourite, setFavourite] = useState(note?.is_favourite ?? false);
  const [tags, setTags] = useState<string[]>(note?.tags ?? []);
  const [tagDraft, setTagDraft] = useState("");

  const canSave = title.trim().length > 0 && listId.length > 0 && !pending;

  function addTagParts(parts: string[]) {
    setTagDraft("");
    if (parts.length === 0) return;
    setTags((current) => {
      const seen = new Set(current.map((tag) => tag.toLowerCase()));
      const next = [...current];
      for (const part of parts) {
        const key = part.toLowerCase();
        if (seen.has(key) || next.length >= 20) continue;
        seen.add(key);
        next.push(part);
      }
      return next;
    });
  }

  function addTags(raw: string) {
    addTagParts(
      raw
        .split(",")
        .map((part) => part.trim())
        .filter(Boolean),
    );
  }

  const tagNeedle = tagDraft.trim().toLowerCase();
  const addedTagKeys = new Set(tags.map((tag) => tag.toLowerCase()));
  const tagSuggestions = tagNeedle
    ? tagVocabulary
        .filter(
          (candidate) =>
            candidate.tag.toLowerCase().includes(tagNeedle) &&
            !addedTagKeys.has(candidate.tag.toLowerCase()),
        )
        .slice(0, 5)
    : [];

  return (
    <div className="w-80 space-y-3">
      <Heading variant="rail">{note ? "Edit note" : "New note"}</Heading>
      <Field label="Title">
        <Input
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          autoFocus
        />
      </Field>
      <Field label="Body">
        <Textarea
          rows={3}
          value={body}
          onChange={(event) => setBody(event.target.value)}
        />
      </Field>
      <Field label="Link (optional)">
        <Input
          value={url}
          onChange={(event) => setUrl(event.target.value)}
        />
      </Field>
      <Field label="List">
        <Select
          value={listId}
          onChange={(event) => setListId(event.target.value)}
        >
          {lists.map((list) => (
            <option key={list.id} value={list.id}>
              {list.name}
            </option>
          ))}
        </Select>
      </Field>
      <button
        type="button"
        role="switch"
        aria-checked={favourite}
        onClick={() => setFavourite((value) => !value)}
        className={cn(
          "inline-flex items-center gap-2 rounded-md border px-3 py-1.5 text-label transition-colors",
          favourite
            ? "border-accent-gold-soft bg-accent-gold-pale text-accent-gold-dark"
            : "border-border-default bg-bg-card text-text-muted hover:text-text-primary",
        )}
      >
        <span aria-hidden="true">{favourite ? "★" : "☆"}</span> Favourite
      </button>
      <Field label="Tags">
        <Input
          value={tagDraft}
          placeholder="Add a tag, comma or Enter"
          onChange={(event) => setTagDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === ",") {
              event.preventDefault();
              addTags(tagDraft);
            }
          }}
          onBlur={() => addTags(tagDraft)}
        />
      </Field>
      {tagSuggestions.length > 0 ? (
        <div
          data-testid="note-tag-suggestions"
          className="divide-y divide-border-subtle overflow-hidden rounded-md border border-border-subtle"
        >
          {tagSuggestions.map((suggestion) => (
            <Button
              key={suggestion.tag}
              variant="text"
              size="sm"
              fullWidth
              className="justify-start py-2"
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => addTagParts([suggestion.tag])}
            >
              #{suggestion.tag}
            </Button>
          ))}
        </div>
      ) : null}
      {tags.length > 0 ? (
        <div className="flex flex-wrap gap-1.5" data-testid="note-editor-tags">
          {tags.map((tag) => (
            <Chip key={tag} variant="neutral" micro>
              {tag}
              <button
                type="button"
                aria-label={`Remove tag ${tag}`}
                onClick={() =>
                  setTags((current) => current.filter((item) => item !== tag))
                }
                className="ml-0.5 text-text-dim hover:text-text-primary"
              >
                ×
              </button>
            </Chip>
          ))}
        </div>
      ) : null}
      <div className="flex justify-end gap-2 pt-1">
        {note ? (
          <Button
            variant="danger"
            size="sm"
            onClick={onDelete}
            disabled={pending}
            className="mr-auto"
          >
            Delete
          </Button>
        ) : null}
        <Button variant="ghost" size="sm" onClick={onCancel} disabled={pending}>
          Cancel
        </Button>
        <Button
          variant="gold"
          size="sm"
          loading={pending}
          disabled={!canSave}
          onClick={() =>
            onSave({
              list_id: listId,
              title: title.trim(),
              body: body.trim(),
              url: url.trim(),
              is_favourite: favourite,
              tags,
            })
          }
        >
          Save
        </Button>
      </div>
    </div>
  );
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
    <div className="w-80 space-y-3">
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
    <div className="w-80 space-y-3">
      <Heading variant="rail">{list.name}</Heading>
      <Field label="Name">
        <Input
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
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
            <Chip key={task.id} variant="gold" micro>
              ↳ {task.title}
              <button
                type="button"
                aria-label={`Unlink ${task.title}`}
                onClick={() => onUnlink(task.id)}
                className="ml-0.5 text-accent-gold-dark hover:text-text-primary"
              >
                ×
              </button>
            </Chip>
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

export function Notes() {
  const {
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
  } = useNotesPage();

  return (
    <div className="flex h-full min-h-0 flex-col md:flex-row">
      <aside className="shrink-0 border-b border-border-subtle bg-bg-rail p-3 md:w-52 md:border-b-0 md:border-r md:p-4">
        <SectionLabel className="px-2 pb-2">Your lists</SectionLabel>
        {listsLoading ? (
          <LoadingText />
        ) : lists.length === 0 ? (
          <EmptyState>No lists yet.</EmptyState>
        ) : (
          <div className="flex gap-1 overflow-x-auto md:flex-col md:overflow-visible">
            {lists.map((list) => {
              const active = list.id === selectedList?.id;
              return (
                <button
                  key={list.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => selectList(list.id)}
                  className={cn(
                    "flex w-full min-w-0 shrink-0 items-center gap-2 rounded-md border px-2.5 py-2 text-left transition-colors md:shrink",
                    active
                      ? "border-border-default bg-bg-card"
                      : "border-transparent hover:bg-bg-chip",
                  )}
                >
                  <span className="min-w-0 flex-1">
                    <span
                      className={cn(
                        "block truncate text-body-sm",
                        active ? "text-text-primary" : "text-text-secondary",
                      )}
                    >
                      {list.name}
                    </span>
                    {(list.linked_tasks ?? []).length > 0 ? (
                      <Chip variant="gold" micro className="mt-1 max-w-full">
                        <span className="min-w-0 truncate">
                          ↳ {list.linked_tasks[0].title}
                          {list.linked_tasks.length > 1
                            ? ` +${list.linked_tasks.length - 1}`
                            : ""}
                        </span>
                      </Chip>
                    ) : null}
                  </span>
                  <span className="shrink-0 text-label text-text-dim">
                    {list.note_count}
                  </span>
                </button>
              );
            })}
          </div>
        )}
        <button
          type="button"
          onClick={openNewList}
          className="mt-2 w-full rounded-md border border-dashed border-border-default px-2 py-2 text-label text-text-dim transition-colors hover:text-text-primary"
        >
          + New list
        </button>
      </aside>

      <section className="flex min-h-0 min-w-0 flex-1 flex-col bg-bg-page">
        {error ? (
          <div className="px-6 pt-4">
            <Banner tone="danger">{error}</Banner>
          </div>
        ) : null}
        <div className="flex items-start justify-between gap-3 border-b border-border-subtle px-6 py-5">
          <div className="min-w-0">
            <Heading variant="section" as="h1">
              {selectedList?.name ?? "Notes"}
            </Heading>
            {selectedList ? (
              <Text variant="muted" className="mt-1 block">
                {subtitleFor(selectedList, starred)}
              </Text>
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
            <button
              key={tag}
              type="button"
              aria-label={`Clear tag filter ${tag}`}
              onClick={() => toggleTagFilter(tag)}
            >
              <Chip variant="gold" micro>
                #{tag} ×
              </Chip>
            </button>
          ))}
          {selectedTags.length > 0 ? (
            <Button variant="ghost" size="sm" onClick={clearTagFilter}>
              Clear tags
            </Button>
          ) : null}
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-6 pb-6">
          {!selectedList ? (
            <EmptyState>Choose a list, or create one to start collecting notes.</EmptyState>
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
            <ul className="space-y-2.5">
              {notes.map((note) => (
                <Card
                  as="li"
                  key={note.id}
                  variant="default"
                  padding="sm"
                  className={cn(
                    "flex items-start gap-3",
                    note.is_favourite &&
                      "border-l-[3px] border-l-accent-gold",
                  )}
                >
                  <IconButton
                    size="md"
                    label={
                      note.is_favourite
                        ? `Remove “${note.title}” from favourites`
                        : `Add “${note.title}” to favourites`
                    }
                    onClick={() => void toggleFavourite(note)}
                    className={note.is_favourite ? "text-accent-gold" : undefined}
                  >
                    <span aria-hidden="true">
                      {note.is_favourite ? "★" : "☆"}
                    </span>
                  </IconButton>
                  <div className="min-w-0 flex-1">
                    <button
                      type="button"
                      onClick={(event) => openEditNote(event, note)}
                      className="w-full text-left"
                    >
                      <Text variant="body-strong" className="block">
                        {note.title}
                      </Text>
                      {note.body ? (
                        <Text variant="muted" className="mt-0.5 block">
                          {note.body}
                        </Text>
                      ) : null}
                      {note.url ? (
                        <Text
                          variant="label"
                          className="mt-1 block text-accent-gold-dark"
                        >
                          {note.url}
                        </Text>
                      ) : null}
                      <span className="mt-1.5 flex items-center gap-2">
                        <Text variant="micro">
                          Added {formatDate(note.created_at)}
                        </Text>
                        {note.is_favourite ? (
                          <Chip variant="gold" micro>
                            ★ Favourite
                          </Chip>
                        ) : null}
                      </span>
                    </button>
                    {note.tags.length > 0 ? (
                      <div className="mt-1.5 flex flex-wrap gap-1.5">
                        {note.tags.map((tag) => {
                          const active = selectedTags.some(
                            (selected) =>
                              selected.toLowerCase() === tag.toLowerCase(),
                          );
                          return (
                            <button
                              key={tag}
                              type="button"
                              aria-pressed={active}
                              data-testid={`note-tag-${note.id}-${tag}`}
                              onClick={() => toggleTagFilter(tag)}
                            >
                              <Chip variant={active ? "gold" : "neutral"} micro>
                                #{tag}
                              </Chip>
                            </button>
                          );
                        })}
                      </div>
                    ) : null}
                  </div>
                </Card>
              ))}
            </ul>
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

      {editor ? (
        <Popover
          open
          onClose={closeEditor}
          anchorRef={editorAnchorRef}
          align="end"
          width={320}
          role="dialog"
          padded={false}
          className="p-4"
        >
          <NoteEditor
            key={editor.mode === "edit" ? editor.note.id : "new"}
            note={editor.mode === "edit" ? editor.note : null}
            lists={lists}
            tagVocabulary={tagVocabulary}
            defaultListId={activeListId}
            pending={pending}
            onCancel={closeEditor}
            onSave={saveNote}
            onDelete={deleteCurrentNote}
          />
        </Popover>
      ) : null}
    </div>
  );
}
