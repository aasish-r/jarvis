import type {
  Note,
  NoteCreate,
  NoteFilters,
  NoteList,
  NoteListCreate,
  NoteListUpdate,
  NoteTag,
  NoteUpdate,
} from "../types/notes";
import api from "./client";

export async function listNoteLists(): Promise<NoteList[]> {
  const res = await api.get<NoteList[]>("/notes/lists");
  return res.data;
}

export async function createNoteList(data: NoteListCreate): Promise<NoteList> {
  const res = await api.post<NoteList>("/notes/lists", data);
  return res.data;
}

export async function updateNoteList(
  listId: string,
  data: NoteListUpdate,
): Promise<NoteList> {
  const res = await api.patch<NoteList>(`/notes/lists/${listId}`, data);
  return res.data;
}

export async function deleteNoteList(listId: string): Promise<void> {
  await api.delete(`/notes/lists/${listId}`);
}

export async function listNotes(filters: NoteFilters = {}): Promise<Note[]> {
  const { tags, ...rest } = filters;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(rest)) {
    if (value === undefined || value === null) continue;
    params.append(key, String(value));
  }
  // The API takes a repeated `tag` query parameter, not `tags[]`.
  for (const tag of tags ?? []) {
    params.append("tag", tag);
  }
  const res = await api.get<Note[]>("/notes", { params });
  return res.data;
}

export async function createNote(data: NoteCreate): Promise<Note> {
  const res = await api.post<Note>("/notes", data);
  return res.data;
}

export async function updateNote(
  noteId: string,
  data: NoteUpdate,
): Promise<Note> {
  const res = await api.patch<Note>(`/notes/${noteId}`, data);
  return res.data;
}

export async function deleteNote(noteId: string): Promise<void> {
  await api.delete(`/notes/${noteId}`);
}

/** Undo a note delete (#576): the note returns with its comments and attachments. */
export async function restoreNote(noteId: string): Promise<Note> {
  const res = await api.post<Note>(`/notes/${noteId}/restore`);
  return res.data;
}

export async function getTags(): Promise<NoteTag[]> {
  const res = await api.get<NoteTag[]>("/notes/tags");
  return res.data;
}

export async function linkNoteListTask(
  listId: string,
  taskId: string,
): Promise<void> {
  await api.post(`/notes/lists/${listId}/tasks`, { task_id: taskId });
}

export async function unlinkNoteListTask(
  listId: string,
  taskId: string,
): Promise<void> {
  await api.delete(`/notes/lists/${listId}/tasks/${taskId}`);
}
