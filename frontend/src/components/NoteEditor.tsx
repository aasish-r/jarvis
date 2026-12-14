import { useEffect, useId, useState } from "react";
import { Button, Field, Heading, Input, Select, Text, Textarea } from "../ui";
import type { NoteFormValues } from "../hooks/useNotesPage";
import type { Note, NoteList, NoteTag } from "../types/notes";

/** The server's tag limit (`MAX_TAG_LENGTH` in the notes service). */
export const MAX_TAG_LENGTH = 50;
const MAX_TAGS = 20;

/**
 * The one Notes editor. Today only `/notes` hosts it (the Pane host injects no
 * write affordances, so `notes.list` renders the shared `NotesView` read-only),
 * but the form itself is the single implementation — extend it here, never in a
 * host, so a surface that gains editing inherits the same behaviour.
 *
 * It fills the width its host gives it. With `formId` it draws no action row:
 * the host's footer holds Cancel and Save (`type="submit" form={formId}`), so
 * edit mode in the detail modal has one footer. `onDirtyChange` tells the host
 * whether there are unsaved edits, so Escape can keep the draft instead of
 * closing silently.
 */
export function NoteEditor({
  note,
  lists,
  tagVocabulary,
  defaultListId,
  onSave,
  onCancel,
  pending,
  formId,
  onDirtyChange,
  notice,
}: {
  note: Note | null;
  lists: NoteList[];
  tagVocabulary: NoteTag[];
  defaultListId: string | null;
  onSave: (values: NoteFormValues) => void;
  onCancel: () => void;
  pending: boolean;
  /** Set when the host owns the action row (its footer submits this form). */
  formId?: string;
  onDirtyChange?: (dirty: boolean) => void;
  /** A message the host wants shown, e.g. "You have unsaved changes". */
  notice?: string | null;
}) {
  const uid = useId();
  const ids = {
    title: `${uid}-title`,
    body: `${uid}-body`,
    url: `${uid}-url`,
    list: `${uid}-list`,
    tags: `${uid}-tags`,
  };
  const [title, setTitle] = useState(note?.title ?? "");
  const [body, setBody] = useState(note?.body ?? "");
  const [url, setUrl] = useState(note?.url ?? "");
  const [listId, setListId] = useState(note?.list_id ?? defaultListId ?? "");
  const [favourite, setFavourite] = useState(note?.is_favourite ?? false);
  const [tags, setTags] = useState<string[]>(note?.tags ?? []);
  const [tagDraft, setTagDraft] = useState("");
  const [tagError, setTagError] = useState<string | null>(null);

  const initialTags = (note?.tags ?? []).join("\n");
  const dirty =
    title !== (note?.title ?? "") ||
    body !== (note?.body ?? "") ||
    url !== (note?.url ?? "") ||
    favourite !== (note?.is_favourite ?? false) ||
    tags.join("\n") !== initialTags ||
    tagDraft.trim() !== "" ||
    (note === null && listId !== (defaultListId ?? ""));
  useEffect(() => {
    onDirtyChange?.(dirty);
  }, [dirty, onDirtyChange]);

  const canSave = title.trim().length > 0 && listId.length > 0 && !pending;

  function addTagParts(parts: string[]) {
    if (parts.length === 0) {
      setTagDraft("");
      return;
    }
    const tooLong = parts.find((part) => part.length > MAX_TAG_LENGTH);
    if (tooLong) {
      // Keep what was typed so it can be shortened; say the limit plainly.
      setTagError(`A tag can be at most ${MAX_TAG_LENGTH} characters.`);
      parts = parts.filter((part) => part.length <= MAX_TAG_LENGTH);
    } else {
      setTagError(null);
      setTagDraft("");
    }
    setTags((current) => {
      const seen = new Set(current.map((tag) => tag.toLowerCase()));
      const next = [...current];
      for (const part of parts) {
        const key = part.toLowerCase();
        if (seen.has(key) || next.length >= MAX_TAGS) continue;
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

  const submit = () =>
    onSave({
      list_id: listId,
      title: title.trim(),
      body: body.trim(),
      url: url.trim(),
      is_favourite: favourite,
      tags,
    });

  return (
    <form
      id={formId}
      className="w-full min-w-0 space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (canSave) submit();
      }}
    >
      {formId ? null : (
        <Heading variant="rail">{note ? "Edit note" : "New note"}</Heading>
      )}
      {notice ? (
        <Text variant="label" tone="danger" role="alert">
          {notice}
        </Text>
      ) : null}
      <Field label="Title" htmlFor={ids.title}>
        <Input
          id={ids.title}
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          autoFocus
        />
      </Field>
      <Field label="Body" htmlFor={ids.body}>
        <Textarea
          id={ids.body}
          rows={3}
          value={body}
          onChange={(event) => setBody(event.target.value)}
        />
      </Field>
      <Field label="Link (optional)" htmlFor={ids.url}>
        <Input
          id={ids.url}
          value={url}
          onChange={(event) => setUrl(event.target.value)}
        />
      </Field>
      <Field label="List" htmlFor={ids.list}>
        <Select
          id={ids.list}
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
      <Button
        role="switch"
        aria-checked={favourite}
        variant={favourite ? "gold-outline" : "secondary"}
        size="sm"
        onClick={() => setFavourite((value) => !value)}
      >
        <span aria-hidden="true">{favourite ? "★" : "☆"}</span> Favourite
      </Button>
      <Field label="Tags" htmlFor={ids.tags}>
        <Input
          id={ids.tags}
          value={tagDraft}
          placeholder="Add a tag, comma or Enter"
          onChange={(event) => {
            setTagDraft(event.target.value);
            setTagError(null);
          }}
          invalid={tagError !== null}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === ",") {
              event.preventDefault();
              addTags(tagDraft);
            }
          }}
          onBlur={() => addTags(tagDraft)}
        />
      </Field>
      {tagError ? (
        <Text variant="label" tone="danger" role="alert">
          {tagError}
        </Text>
      ) : null}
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
            <Button
              key={tag}
              variant="secondary"
              size="sm"
              aria-label={`Remove tag ${tag}`}
              className="max-w-full [overflow-wrap:anywhere]"
              onClick={() =>
                setTags((current) => current.filter((item) => item !== tag))
              }
            >
              {tag} <span aria-hidden="true">×</span>
            </Button>
          ))}
        </div>
      ) : null}
      {formId ? null : (
        <div className="flex justify-end gap-2 pt-1">
          <Button
            variant="ghost"
            size="sm"
            onClick={onCancel}
            disabled={pending}
          >
            Cancel
          </Button>
          <Button
            type="submit"
            variant="gold"
            size="sm"
            loading={pending}
            disabled={!canSave}
          >
            Save
          </Button>
        </div>
      )}
    </form>
  );
}
