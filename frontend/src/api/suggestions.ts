import type { Suggestion, SuggestionFieldsPatch } from "../types/api";
import api, { awaitReconciled } from "./client";

export async function listPending(): Promise<Suggestion[]> {
  const res = await api.get<Suggestion[]>("/suggestions");
  return res.data;
}

export async function listPlanning(journalDate: string): Promise<Suggestion[]> {
  const res = await api.get<Suggestion[]>("/suggestions/planning", {
    params: { journal_date: journalDate },
  });
  return res.data;
}

export async function getCount(): Promise<number> {
  const res = await api.get<{ count: number }>("/suggestions/count");
  return res.data.count;
}

export async function editSuggestion(
  id: string,
  body_text: string,
): Promise<Suggestion> {
  const res = await api.patch<Suggestion>(`/suggestions/${id}`, { body_text });
  return awaitReconciled(res);
}

/**
 * Patch the task-shaped fields of a pending suggestion from the review Pane.
 * The server merges only the keys sent and validates the merged payload with
 * the task create schema, so a bad repeat/date comes back as a 422 message.
 */
export async function updateSuggestionFields(
  id: string,
  patch: SuggestionFieldsPatch,
): Promise<Suggestion> {
  const res = await api.patch<Suggestion>(`/suggestions/${id}/fields`, patch);
  return awaitReconciled(res);
}

export async function editPlanningSuggestion(
  id: string,
  parsed_data: Record<string, unknown>,
): Promise<Suggestion> {
  const res = await api.patch<Suggestion>(
    `/suggestions/${id}/planning`,
    parsed_data,
  );
  return awaitReconciled(res);
}

export async function approveSuggestion(
  id: string,
): Promise<{ approved: boolean }> {
  const res = await api.post<{ approved: boolean }>(
    `/suggestions/${id}/approve`,
  );
  return awaitReconciled(res);
}

export async function dismissSuggestion(
  id: string,
): Promise<{ dismissed: boolean }> {
  const res = await api.post<{ dismissed: boolean }>(
    `/suggestions/${id}/dismiss`,
  );
  return awaitReconciled(res);
}
