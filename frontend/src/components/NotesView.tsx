import type { MouseEvent } from "react";
import { Card, Chip, cn, IconButton, Text } from "../ui";

/**
 * The one Notes renderer. Both hosts draw the same note cards from it:
 *
 * - `pages/Notes.tsx` passes the page's write affordances (`onEdit`,
 *   `onToggleFavourite`, `onToggleTag`), so every card is interactive.
 * - `viewComponents/NoteListView.tsx` passes only the affordances its host
 *   injects. The Pane host injects none, so the same tree renders read-only —
 *   the star and tags become quiet status marks instead of controls.
 *
 * Any behaviour added to a card here works on both surfaces; do not fork it in
 * a host.
 */

/**
 * The minimum a surface must know about a note to render it. `Note` from
 * `/notes` and the Assistant's `notes.list` payload item both satisfy it;
 * `created_at` is optional because the search payload omits it.
 */
export interface NoteViewItem {
  id: string;
  title: string;
  body?: string | null;
  url?: string | null;
  is_favourite: boolean;
  tags?: string[];
  created_at?: string | null;
}

export interface NotesViewProps<T extends NoteViewItem> {
  notes: T[];
  /** The page's active tag filter; absent on read-only hosts. */
  selectedTags?: string[];
  /** When present, tag chips toggle the page's filter. */
  onToggleTag?(tag: string): void;
  /** When present, the star is a write; otherwise it is a status mark. */
  onToggleFavourite?(note: T): void;
  /** Host-injected edit affordance; the Pane host injects none. */
  onEdit?(note: T, event: MouseEvent<HTMLButtonElement>): void;
}

function formatDate(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export function NotesView<T extends NoteViewItem>({
  notes,
  selectedTags,
  onToggleTag,
  onToggleFavourite,
  onEdit,
}: NotesViewProps<T>) {
  return (
    <ul className="space-y-2.5" data-testid="note-list">
      {notes.map((note) => {
        const tags = note.tags ?? [];
        return (
          <Card
            as="li"
            key={note.id}
            variant="default"
            padding="sm"
            className={cn(
              "flex items-start gap-3",
              note.is_favourite && "border-l-[3px] border-l-accent-gold",
            )}
          >
            {onToggleFavourite ? (
              <IconButton
                size="md"
                label={
                  note.is_favourite
                    ? `Remove “${note.title}” from favourites`
                    : `Add “${note.title}” to favourites`
                }
                onClick={() => onToggleFavourite(note)}
                className={note.is_favourite ? "text-accent-gold" : undefined}
              >
                <span aria-hidden="true">{note.is_favourite ? "★" : "☆"}</span>
              </IconButton>
            ) : note.is_favourite ? (
              <span
                role="img"
                aria-label="Favourite"
                data-testid={`note-star-${note.id}`}
                className="text-accent-gold"
              >
                ★
              </span>
            ) : null}
            <div className="min-w-0 flex-1">
              <NoteBody
                note={note}
                onEdit={
                  onEdit
                    ? (event: MouseEvent<HTMLButtonElement>) =>
                        onEdit(note, event)
                    : undefined
                }
              />
              {tags.length > 0 ? (
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {tags.map((tag) => {
                    const active =
                      selectedTags?.some(
                        (selected) =>
                          selected.toLowerCase() === tag.toLowerCase(),
                      ) ?? false;
                    if (!onToggleTag) {
                      // Read-only host: the chip is information, not a filter.
                      return (
                        <Chip
                          key={tag}
                          variant="neutral"
                          micro
                          data-testid={`note-tag-${note.id}-${tag}`}
                        >
                          #{tag}
                        </Chip>
                      );
                    }
                    return (
                      <button
                        key={tag}
                        type="button"
                        aria-pressed={active}
                        data-testid={`note-tag-${note.id}-${tag}`}
                        onClick={() => onToggleTag(tag)}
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
        );
      })}
    </ul>
  );
}

function NoteBody({
  note,
  onEdit,
}: {
  note: NoteViewItem;
  onEdit?: (event: MouseEvent<HTMLButtonElement>) => void;
}) {
  const contents = (
    <>
      <Text variant="body-strong" className="block">
        {note.title}
      </Text>
      {note.body ? (
        // The body is written text, not a label: a note saved from a
        // conversation arrives as paragraphs and "-"/"1." lists, and the AI
        // and the user both rely on those line breaks to keep it scannable.
        // Preserve them; without this every note renders as one wall of text.
        <Text variant="muted" className="mt-0.5 block whitespace-pre-line">
          {note.body}
        </Text>
      ) : null}
      {note.url ? (
        <Text variant="label" className="mt-1 block text-accent-gold-dark">
          {note.url}
        </Text>
      ) : null}
      {note.created_at || note.is_favourite ? (
        <span className="mt-1.5 flex items-center gap-2">
          {note.created_at ? (
            <Text variant="micro">Added {formatDate(note.created_at)}</Text>
          ) : null}
          {note.is_favourite ? (
            <Chip variant="gold" micro>
              ★ Favourite
            </Chip>
          ) : null}
        </span>
      ) : null}
    </>
  );

  if (!onEdit) return <div>{contents}</div>;

  return (
    <button type="button" onClick={onEdit} className="w-full text-left">
      {contents}
    </button>
  );
}
