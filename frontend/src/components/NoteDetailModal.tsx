import { useMemo, useState } from "react";
import type { CommentParent } from "../api/comments";
import type { NoteFormValues } from "../hooks/useNotesPage";
import type { Note, NoteList, NoteTag } from "../types/notes";
import { Banner, Button, Chip, Modal, SectionLabel, Text } from "../ui";
import { CommentThread } from "./CommentThread";
import { NoteEditor } from "./NoteEditor";

const EDIT_FORM_ID = "note-detail-edit-form";

interface Props {
  note: Note;
  lists: NoteList[];
  tagVocabulary: NoteTag[];
  pending: boolean;
  error?: string | null;
  onClose: () => void;
  /** Refresh the page's note list (the card's comment count) after a comment write. */
  onCommentsChanged?: () => void;
  /** Resolves true when the save landed; the detail then leaves edit mode. */
  onSave(values: NoteFormValues): Promise<boolean>;
  onDelete(): Promise<boolean>;
}

function formatAdded(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

/**
 * The note detail: the full note (title, body, link, tags, favourite and added
 * date) with its comment thread below, opened from `/notes`. It is view-first —
 * reading is the default and `Edit` swaps the body for the shared `NoteEditor`
 * in place, so the detail and the list never fork the write form.
 *
 * Comments and photos are the shared task-comment surface parameterized by
 * parent, so a note gets the exact same composer/attachment flow as a task.
 */
export function NoteDetailModal({
  note,
  lists,
  tagVocabulary,
  pending,
  error,
  onClose,
  onCommentsChanged,
  onSave,
  onDelete,
}: Props) {
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  // Stable parent so the shared thread does not refetch on every render.
  const commentParent = useMemo<CommentParent>(
    () => ({ noteId: note.id }),
    [note.id],
  );
  const tags = note.tags ?? [];
  const favourite = note.is_favourite;

  // Escape and a click outside must never throw an edit away silently: with
  // unsaved changes the draft stays open and says what to do (#576).
  function requestClose() {
    if (editing && dirty) {
      setNotice("You have unsaved changes. Save them, or choose Cancel.");
      return;
    }
    onClose();
  }

  function handleSave(values: NoteFormValues) {
    setSaving(true);
    void onSave(values).then((saved) => {
      setSaving(false);
      if (saved) {
        setEditing(false);
        setDirty(false);
        setNotice(null);
      }
    });
  }

  return (
    <Modal
      open
      onClose={requestClose}
      size="xl"
      title={note.title}
      eyebrow={note.list_name}
      ariaLabel={`Note: ${note.title}`}
      footer={
        editing ? (
          <>
            <Button
              variant="ghost"
              disabled={pending || saving}
              onClick={() => {
                setEditing(false);
                setDirty(false);
                setNotice(null);
              }}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              form={EDIT_FORM_ID}
              variant="gold"
              loading={pending || saving}
            >
              Save
            </Button>
          </>
        ) : (
          <>
            <Button
              variant="danger-text"
              className="mr-auto"
              disabled={pending}
              onClick={() => void onDelete()}
            >
              Delete note
            </Button>
            <Button variant="ghost" onClick={onClose} disabled={pending}>
              Close
            </Button>
            <Button
              variant="gold"
              disabled={pending}
              onClick={() => setEditing(true)}
            >
              Edit
            </Button>
          </>
        )
      }
    >
      <div className="space-y-4" data-testid="note-detail">
        {error ? <Banner tone="danger">{error}</Banner> : null}

        {editing ? (
          <NoteEditor
            key={note.id}
            note={note}
            lists={lists}
            tagVocabulary={tagVocabulary}
            defaultListId={note.list_id}
            pending={pending || saving}
            formId={EDIT_FORM_ID}
            notice={notice}
            onDirtyChange={setDirty}
            onSave={handleSave}
            onCancel={() => setEditing(false)}
          />
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2">
              {favourite ? (
                <Chip variant="gold" micro>
                  ★ Favourite
                </Chip>
              ) : null}
              <Text variant="label">Added {formatAdded(note.created_at)}</Text>
              {tags.map((tag) => (
                <Chip
                  key={tag}
                  variant="neutral"
                  micro
                  data-testid={`note-detail-tag-${tag}`}
                >
                  #{tag}
                </Chip>
              ))}
            </div>

            {note.body ? (
              <Text
                as="p"
                variant="prose"
                className="whitespace-pre-line break-words [overflow-wrap:anywhere]"
                data-testid="note-detail-body"
              >
                {note.body}
              </Text>
            ) : (
              <Text variant="dim">This note has no body yet.</Text>
            )}

            {note.url ? (
              <Text
                as="a"
                href={note.url}
                target="_blank"
                rel="noopener noreferrer"
                variant="label"
                className="block break-all text-accent-umber [overflow-wrap:anywhere] hover:underline"
                data-testid="note-detail-url"
              >
                {note.url}
              </Text>
            ) : null}

            <div className="border-t border-border-subtle pt-4">
              <SectionLabel className="mb-2 block">Comments</SectionLabel>
              <CommentThread
                parent={commentParent}
                onChanged={onCommentsChanged}
              />
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}
