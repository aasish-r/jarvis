import { EmptyState, Heading, SectionLabel, Text } from "../ui";
import { NotesView } from "../components/NotesView";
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
  /** Present once notes carry comments; older payloads omit it. */
  comment_count?: number;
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
 *
 * This is only the payload adapter — the note cards themselves come from
 * `components/NotesView.tsx`, the one Notes renderer shared with `/notes`. The
 * host decides the affordances: the Pane injects none, so the cards render
 * read-only; a Workspace host may inject `onEdit` and the same renderer makes
 * each note editable. `notes.list` declares no capability actions on either the
 * web registry or the backend spec, so the Pane owns no write of its own.
 */
export function NoteListView({
  payload,
  onEdit,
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
      <NotesView
        notes={notes}
        onOpen={onEdit ? (note) => onEdit(note) : undefined}
      />
    </div>
  );
}
