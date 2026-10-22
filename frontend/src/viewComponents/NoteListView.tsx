import { Card, Chip, EmptyState, Heading, SectionLabel, Text } from "../ui";
import type { ViewComponentProps } from "./registry";

export interface NoteListViewItem {
  id: string;
  list_id: string;
  list_name: string;
  title: string;
  body?: string | null;
  url?: string | null;
  is_favourite: boolean;
  tags?: string[];
}

export interface NoteListViewList {
  id: string;
  name: string;
  count: number;
}

export interface NoteListViewPayload extends Record<string, unknown> {
  query?: string | null;
  list_name?: string | null;
  matched?: boolean;
  total?: number;
  lists?: NoteListViewList[];
  notes?: NoteListViewItem[];
}

function emptyCopy(payload: NoteListViewPayload): string {
  if (payload.list_name)
    return `No favourites saved in “${payload.list_name}” yet.`;
  if (payload.query) return `Nothing of yours matched “${payload.query}”.`;
  return "No notes saved yet.";
}

/**
 * Renders the `notes.list` View Ref: the Assistant's `notes.search` result.
 * Presentational only — writes happen on `/notes` or through chat capabilities.
 */
export function NoteListView({
  payload,
}: ViewComponentProps<NoteListViewPayload>) {
  const notes = payload.notes ?? [];
  const total = payload.total ?? notes.length;

  if (!payload.matched || notes.length === 0) {
    return (
      <div data-testid="notes-list-view">
        <EmptyState>{emptyCopy(payload)}</EmptyState>
      </div>
    );
  }

  return (
    <div className="space-y-3" data-testid="notes-list-view">
      <div className="flex items-baseline justify-between gap-3">
        <Heading variant="section">{payload.list_name ?? "Your notes"}</Heading>
        <SectionLabel>
          {total} {total === 1 ? "note" : "notes"} · notes.search
        </SectionLabel>
      </div>
      {payload.query ? (
        <Text variant="muted">Matching “{payload.query}”</Text>
      ) : null}
      <ul className="space-y-2">
        {notes.map((note) => (
          <Card
            as="li"
            key={note.id}
            variant={note.is_favourite ? "ai" : "default"}
            padding="sm"
          >
            <div className="flex items-start gap-2">
              {note.is_favourite ? (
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
                <Text variant="body-strong">{note.title}</Text>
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
                {(note.tags ?? []).length > 0 ? (
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {(note.tags ?? []).map((tag) => (
                      <Chip
                        key={tag}
                        variant="neutral"
                        micro
                        data-testid={`note-tag-${note.id}-${tag}`}
                      >
                        #{tag}
                      </Chip>
                    ))}
                  </div>
                ) : null}
              </div>
              {note.is_favourite ? (
                <Chip variant="gold" micro>
                  Favourite
                </Chip>
              ) : null}
            </div>
          </Card>
        ))}
      </ul>
    </div>
  );
}
