import type {
  Idea,
  IdeaCreate,
  IdeaFilters,
  IdeaList,
  IdeaListCreate,
  IdeaListUpdate,
  IdeaUpdate,
} from "../types/ideas";
import api from "./client";

export async function listIdeaLists(): Promise<IdeaList[]> {
  const res = await api.get<IdeaList[]>("/ideas/lists");
  return res.data;
}

export async function createIdeaList(data: IdeaListCreate): Promise<IdeaList> {
  const res = await api.post<IdeaList>("/ideas/lists", data);
  return res.data;
}

export async function updateIdeaList(
  listId: string,
  data: IdeaListUpdate,
): Promise<IdeaList> {
  const res = await api.patch<IdeaList>(`/ideas/lists/${listId}`, data);
  return res.data;
}

export async function deleteIdeaList(listId: string): Promise<void> {
  await api.delete(`/ideas/lists/${listId}`);
}

export async function listIdeas(filters: IdeaFilters = {}): Promise<Idea[]> {
  const res = await api.get<Idea[]>("/ideas", { params: filters });
  return res.data;
}

export async function createIdea(data: IdeaCreate): Promise<Idea> {
  const res = await api.post<Idea>("/ideas", data);
  return res.data;
}

export async function updateIdea(
  ideaId: string,
  data: IdeaUpdate,
): Promise<Idea> {
  const res = await api.patch<Idea>(`/ideas/${ideaId}`, data);
  return res.data;
}

export async function deleteIdea(ideaId: string): Promise<void> {
  await api.delete(`/ideas/${ideaId}`);
}

export async function linkIdeaListTask(
  listId: string,
  taskId: string,
): Promise<void> {
  await api.post(`/ideas/lists/${listId}/tasks`, { task_id: taskId });
}

export async function unlinkIdeaListTask(
  listId: string,
  taskId: string,
): Promise<void> {
  await api.delete(`/ideas/lists/${listId}/tasks/${taskId}`);
}
