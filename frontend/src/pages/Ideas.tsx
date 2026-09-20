import { useMemo, useRef, useState } from "react";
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
import { useIdeaLists, useIdeaMutations, useIdeas } from "../hooks/useIdeas";
import { useOpenTasks } from "../hooks/useOpenTasks";
import type { Idea, IdeaFilters, IdeaList } from "../types/ideas";
import type { TaskSummaryOut } from "../types/planner";

interface IdeaFormValues {
  list_id: string;
  title: string;
  note: string;
  url: string;
  is_favourite: boolean;
}

function formatDate(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

function subtitleFor(list: IdeaList, starred: number): string {
  const count = list.idea_count === 1 ? "idea" : "ideas";
  const linked = (list.linked_tasks ?? []).map((task) => task.title).join(", ");
  const link = linked ? `linked to ${linked}` : "not linked to a task";
  return `${list.idea_count} ${count} · ${starred} starred · ${link}`;
}

function IdeaEditor({
  idea,
  lists,
  defaultListId,
  onSave,
  onDelete,
  onCancel,
  pending,
}: {
  idea: Idea | null;
  lists: IdeaList[];
  defaultListId: string | null;
  onSave: (values: IdeaFormValues) => void;
  onDelete: () => void;
  onCancel: () => void;
  pending: boolean;
}) {
  const [title, setTitle] = useState(idea?.title ?? "");
  const [note, setNote] = useState(idea?.note ?? "");
  const [url, setUrl] = useState(idea?.url ?? "");
  const [listId, setListId] = useState(idea?.list_id ?? defaultListId ?? "");
  const [favourite, setFavourite] = useState(idea?.is_favourite ?? false);

  const canSave = title.trim().length > 0 && listId.length > 0 && !pending;

  return (
    <div className="w-80 space-y-3">
      <Heading variant="rail">{idea ? "Edit idea" : "New idea"}</Heading>
      <Field label="Title">
        <Input
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          autoFocus
        />
      </Field>
      <Field label="Note">
        <Textarea
          rows={3}
          value={note}
          onChange={(event) => setNote(event.target.value)}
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
      <div className="flex justify-end gap-2 pt-1">
        {idea ? (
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
              note: note.trim(),
              url: url.trim(),
              is_favourite: favourite,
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
  list: IdeaList;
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

export function Ideas() {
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

  function openEditIdea(event: React.MouseEvent<HTMLButtonElement>, idea: Idea) {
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
                  onClick={() => setSelectedListId(list.id)}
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
                    {list.idea_count}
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
              {selectedList?.name ?? "Ideas"}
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
              onClick={openNewIdea}
            >
              + New idea
            </Button>
          </div>
        </div>

        <div className="flex items-center gap-2 px-6 py-3">
          <Button
            variant={favouritesOnly ? "gold" : "ghost"}
            size="sm"
            aria-pressed={favouritesOnly}
            onClick={() => setFavouritesOnly((value) => !value)}
          >
            <span aria-hidden="true">★</span> Favourites only
          </Button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-6 pb-6">
          {!selectedList ? (
            <EmptyState>Choose a list, or create one to start collecting ideas.</EmptyState>
          ) : ideasLoading ? (
            <LoadingText />
          ) : ideas.length === 0 ? (
            <EmptyState>
              {favouritesOnly
                ? "No favourites in this list yet."
                : "No ideas in this list yet."}
            </EmptyState>
          ) : (
            <ul className="space-y-2.5">
              {ideas.map((idea) => (
                <Card
                  as="li"
                  key={idea.id}
                  variant="default"
                  padding="sm"
                  className={cn(
                    "flex items-start gap-3",
                    idea.is_favourite &&
                      "border-l-[3px] border-l-accent-gold",
                  )}
                >
                  <IconButton
                    size="md"
                    label={
                      idea.is_favourite
                        ? `Remove “${idea.title}” from favourites`
                        : `Add “${idea.title}” to favourites`
                    }
                    onClick={() =>
                      void run(async () => {
                        await updateIdea({
                          id: idea.id,
                          data: { is_favourite: !idea.is_favourite },
                        });
                      })
                    }
                    className={idea.is_favourite ? "text-accent-gold" : undefined}
                  >
                    <span aria-hidden="true">
                      {idea.is_favourite ? "★" : "☆"}
                    </span>
                  </IconButton>
                  <button
                    type="button"
                    onClick={(event) => openEditIdea(event, idea)}
                    className="min-w-0 flex-1 text-left"
                  >
                    <Text variant="body-strong" className="block">
                      {idea.title}
                    </Text>
                    {idea.note ? (
                      <Text variant="muted" className="mt-0.5 block">
                        {idea.note}
                      </Text>
                    ) : null}
                    {idea.url ? (
                      <Text
                        variant="label"
                        className="mt-1 block text-accent-gold-dark"
                      >
                        {idea.url}
                      </Text>
                    ) : null}
                    <span className="mt-1.5 flex items-center gap-2">
                      <Text variant="micro">
                        Added {formatDate(idea.created_at)}
                      </Text>
                      {idea.is_favourite ? (
                        <Chip variant="gold" micro>
                          ★ Favourite
                        </Chip>
                      ) : null}
                    </span>
                  </button>
                </Card>
              ))}
            </ul>
          )}
        </div>
      </section>

      <Popover
        open={newListOpen}
        onClose={() => setNewListOpen(false)}
        anchorRef={newListAnchorRef}
        width={320}
        role="dialog"
        padded={false}
        className="p-4"
      >
        <NewListPopover
          pending={pending}
          onCancel={() => setNewListOpen(false)}
          onSave={(values) =>
            void run(async () => {
              const created = await createList(values);
              setNewListOpen(false);
              if (created) setSelectedListId(created.id);
            })
          }
        />
      </Popover>

      {selectedList ? (
        <Popover
          open={listSettingsOpen}
          onClose={() => setListSettingsOpen(false)}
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
            onClose={() => setListSettingsOpen(false)}
            onLink={(taskId) =>
              void run(async () => {
                await linkTask({ listId: selectedList.id, taskId });
              })
            }
            onUnlink={(taskId) =>
              void run(async () => {
                await unlinkTask({ listId: selectedList.id, taskId });
              })
            }
            onSave={(values) =>
              void run(async () => {
                await updateList({ id: selectedList.id, data: values });
                setListSettingsOpen(false);
              })
            }
            onDelete={() =>
              void run(async () => {
                await deleteList(selectedList.id);
                setListSettingsOpen(false);
                setSelectedListId(null);
              })
            }
          />
        </Popover>
      ) : null}

      {editor ? (
        <Popover
          open
          onClose={() => setEditor(null)}
          anchorRef={editorAnchorRef}
          align="end"
          width={320}
          role="dialog"
          padded={false}
          className="p-4"
        >
          <IdeaEditor
            key={editor.mode === "edit" ? editor.idea.id : "new"}
            idea={editor.mode === "edit" ? editor.idea : null}
            lists={lists}
            defaultListId={activeListId}
            pending={pending}
            onCancel={() => setEditor(null)}
            onSave={(values) =>
              void run(async () => {
                if (editor.mode === "edit") {
                  await updateIdea({ id: editor.idea.id, data: values });
                } else {
                  await createIdea(values);
                }
                setEditor(null);
              })
            }
            onDelete={() =>
              void run(async () => {
                if (editor.mode !== "edit") return;
                await deleteIdea(editor.idea.id);
                setEditor(null);
              })
            }
          />
        </Popover>
      ) : null}
    </div>
  );
}
