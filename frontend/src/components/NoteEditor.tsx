import { useState } from "react";
import {
  Button,
  Chip,
  cn,
  Field,
  Heading,
  Input,
  Select,
  Textarea,
} from "../ui";
import type { NoteFormValues } from "../hooks/useNotesPage";
import type { Note, NoteList, NoteTag } from "../types/notes";

/**
 * The one Notes editor. Today only `/notes` hosts it (the Pane host injects no
 * write affordances, so `notes.list` renders the shared `NotesView` read-only),
 * but the form itself is the single implementation — extend it here, never in a
 * host, so a surface that gains editing inherits the same behaviour.
 */
export function NoteEditor({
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
        <Input value={url} onChange={(event) => setUrl(event.target.value)} />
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
