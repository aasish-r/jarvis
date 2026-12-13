import type { MouseEvent } from "react";
import { Card, Chip, ChipButton, cn, IconButton, RowButton, Text } from "../ui";

/**
 * The one Notes renderer. Both hosts draw the same note cards from it:
 *
 * - `pages/Notes.tsx` passes the page's write affordances (`onOpen`,
 *   `onToggleFavourite`, `onToggleTag`), so every card is interactive and
 *   opening one shows the note detail (body + comments).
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
 * `created_at` is optional because the search payload omits it, and
 * `comment_count` is optional because older payloads predate note comments.
 */
export interface NoteViewItem {
  id: string;
  title: string;
  body?: string | null;
  url?: string | null;
  is_favourite: boolean;
  tags?: string[];
  created_at?: string | null;
  comment_count?: number;
}

export interface NotesViewProps<T extends NoteViewItem> {
  notes: T[];
  /** The page's active tag filter; absent on read-only hosts. */
  selectedTags?: string[];
  /** When present, tag chips toggle the page's filter. */
  onToggleTag?(tag: string): void;
  /** When present, the star is a write; otherwise it is a status mark. */
  onToggleFavourite?(note: T): void;
  /** Host-injected open affordance (note detail on `/notes`); the Pane host
   * injects none, so that surface stays read-only. */
  onOpen?(note: T): void;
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
  onOpen,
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
              "relative flex items-start gap-3",
              // The whole card shows the focus ring when its open control has
              // focus, so closing the detail returns a ring around the card.
              "has-[[data-row-open]:focus-visible]:outline-2 has-[[data-row-open]:focus-visible]:outline-offset-2 has-[[data-row-open]:focus-visible]:outline-border-focus",
              note.is_favourite && "border-l-[3px] border-l-accent-umber",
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
                className={cn(
                  "relative z-10",
                  note.is_favourite && "text-accent-umber",
                )}
              >
                <span aria-hidden="true">{note.is_favourite ? "★" : "☆"}</span>
              </IconButton>
            ) : note.is_favourite ? (
              <span
                role="img"
                aria-label="Favourite"
                data-testid={`note-star-${note.id}`}
                className="text-accent-umber"
              >
                ★
              </span>
            ) : null}
            <div className="min-w-0 flex-1">
              <NoteBody
                note={note}
                onOpen={onOpen ? () => onOpen(note) : undefined}
              />
              {tags.length > 0 ? (
                <div className="relative z-10 mt-1.5 flex flex-wrap gap-1.5">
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
                      <ChipButton
                        key={tag}
                        active={active}
                        data-testid={`note-tag-${note.id}-${tag}`}
                        onClick={() => onToggleTag(tag)}
                      >
                        #{tag}
                      </ChipButton>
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
  onOpen,
}: {
  note: NoteViewItem;
  onOpen?: (event: MouseEvent<HTMLButtonElement>) => void;
}) {
  const text = (
    <>
      <Text
        variant="body-strong"
        className="block break-words [overflow-wrap:anywhere]"
      >
        {note.title}
      </Text>
      {note.body ? (
        // The body is written text, not a label: a note saved from a
        // conversation arrives as paragraphs and "-"/"1." lists, and the AI
        // and the user both rely on those line breaks to keep it scannable.
        // Preserve them; without this every note renders as one wall of text.
        <Text
          variant="muted"
          className="mt-0.5 line-clamp-3 block whitespace-pre-line break-words [overflow-wrap:anywhere]"
          data-testid={`note-body-${note.id}`}
        >
          {note.body}
        </Text>
      ) : null}
    </>
  );

  const commentCount = note.comment_count ?? 0;
  const hasMeta =
    Boolean(note.created_at) || note.is_favourite || commentCount > 0;

  return (
    <div>
      {/* The link is a sibling of the open button, never nested inside it: an
          anchor inside a button is invalid nesting, and clicking the link must
          navigate rather than open the note. */}
      {onOpen ? (
        <RowButton stretch onClick={onOpen}>
          {text}
        </RowButton>
      ) : (
        text
      )}
      {note.url ? (
        <Text
          as="a"
          href={note.url}
          target="_blank"
          rel="noopener noreferrer"
          variant="label"
          className="relative z-10 mt-1 block break-all text-accent-umber [overflow-wrap:anywhere] hover:underline"
          data-testid={`note-url-${note.id}`}
        >
          {note.url}
        </Text>
      ) : null}
      {hasMeta ? (
        <span className="mt-1.5 flex flex-wrap items-center gap-2">
          {note.created_at ? (
            <Text variant="micro">Added {formatDate(note.created_at)}</Text>
          ) : null}
          {note.is_favourite ? (
            <Chip variant="gold" micro>
              ★ Favourite
            </Chip>
          ) : null}
          {commentCount > 0 ? (
            <Chip
              variant="neutral"
              micro
              data-testid={`note-comment-count-${note.id}`}
            >
              {commentCount} {commentCount === 1 ? "comment" : "comments"}
            </Chip>
          ) : null}
        </span>
      ) : null}
    </div>
  );
}
