export interface NoteListLinkedTask {
  id: string;
  title: string;
}

export interface NoteList {
  id: string;
  name: string;
  description: string;
  note_count: number;
  linked_tasks: NoteListLinkedTask[];
  created_at: string;
  updated_at: string;
}

export interface Note {
  id: string;
  list_id: string;
  list_name: string;
  title: string;
  body: string;
  url: string | null;
  is_favourite: boolean;
  tags: string[];
  /** Number of comments on the note; absent from older payloads. */
  comment_count?: number;
  created_at: string;
  updated_at: string;
}

export interface NoteTag {
  tag: string;
  count: number;
}

export interface NoteListCreate {
  name: string;
  description?: string;
}

export interface NoteListUpdate {
  name?: string;
  description?: string;
}

export interface NoteCreate {
  list_id: string;
  title: string;
  body?: string;
  url?: string;
  is_favourite?: boolean;
  tags?: string[];
}

export interface NoteUpdate {
  list_id?: string;
  title?: string;
  body?: string;
  url?: string;
  is_favourite?: boolean;
  tags?: string[];
}

export interface NoteFilters {
  list_id?: string;
  favourites_only?: boolean;
  q?: string;
  tags?: string[];
}
