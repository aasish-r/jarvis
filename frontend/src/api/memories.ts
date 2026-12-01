import type {
  Memory,
  MemoryCreate,
  MemoryListResponse,
  MemoryPatch,
  PrivateFactPut,
  PrivateFactReveal,
} from "../types/memories";
import api from "./client";

/** Active facts by default; `all` includes forgotten ones for an undo view. */
export async function listMemories(
  status: "active" | "all" = "active",
): Promise<MemoryListResponse> {
  const res = await api.get<MemoryListResponse>("/memories", {
    params: status === "active" ? undefined : { status },
  });
  return res.data;
}

export async function createMemory(data: MemoryCreate): Promise<Memory> {
  const res = await api.post<Memory>("/memories", data);
  return res.data;
}

/**
 * Partial edit; `domain` moves the memory to another group. Moving into a full
 * Everywhere is refused with a 400 whose detail says so.
 */
export async function updateMemory(
  id: string,
  patch: MemoryPatch,
): Promise<Memory> {
  const res = await api.patch<Memory>(`/memories/${id}`, patch);
  return res.data;
}

/** Forget a fact: a soft delete the server can restore. */
export async function forgetMemory(id: string): Promise<void> {
  await api.delete(`/memories/${id}`);
}

export async function restoreMemory(id: string): Promise<Memory> {
  const res = await api.post<Memory>(`/memories/${id}/restore`);
  return res.data;
}

/** Forget every active fact. */
export async function clearMemories(): Promise<void> {
  await api.delete("/memories");
}

/**
 * Replace (or set) one private fact (#543). Write-only: the answer is the
 * row, which never carries the value.
 */
export async function putPrivateFact(body: PrivateFactPut): Promise<Memory> {
  const res = await api.put<Memory>("/memories/private", body);
  return res.data;
}

/**
 * One private fact's value, for the owner's own row (#547). Kept in component
 * memory while shown, never in the query cache or browser storage.
 */
export async function revealPrivateFact(id: string): Promise<string> {
  const res = await api.post<PrivateFactReveal>(`/memories/${id}/reveal`);
  return res.data.value;
}
