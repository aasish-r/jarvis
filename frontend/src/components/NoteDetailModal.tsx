import { useMemo, useState } from "react";
import type { CommentParent } from "../api/comments";
import type { NoteFormValues } from "../hooks/useNotesPage";
import type { Note, NoteList, NoteTag } from "../types/notes";
import { Banner, Button, Chip, Modal, SectionLabel, Text } from "../ui";
import { CommentThread } from "./CommentThread";
import { NoteEditor } from "./NoteEditor";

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
  // Stable parent so the shared thread does not refetch on every render.
  const commentParent = useMemo<CommentParent>(
    () => ({ noteId: note.id }),
    [note.id],
  );
  const tags = note.tags ?? [];
  const favourite = note.is_favourite;

  function handleSave(values: NoteFormValues) {
    setSaving(true);
    void onSave(values).then((saved) => {
      setSaving(false);
      if (saved) setEditing(false);
    });
  }

  return (
    <Modal
      open
      onClose={onClose}
      size="xl"
      title={note.title}
      eyebrow={note.list_name}
      ariaLabel={`Note: ${note.title}`}
      footer={
        editing ? undefined : (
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
          <div className="flex justify-center">
            <NoteEditor
              key={note.id}
              note={note}
              lists={lists}
              tagVocabulary={tagVocabulary}
              defaultListId={note.list_id}
              pending={pending || saving}
              onSave={handleSave}
              onDelete={() => void onDelete()}
              onCancel={() => setEditing(false)}
            />
          </div>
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
                className="whitespace-pre-line"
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
                className="block break-all text-accent-gold-dark hover:underline"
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
