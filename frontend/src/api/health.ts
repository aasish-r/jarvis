import api from "./client";
import type { BleedDay, BleedDayUpsert, CycleContext, HealthAttachmentPatch, HealthDomain, HealthIssue, HealthIssueDetail, HealthIssueListStatus, HealthIssuePatch, HealthIssueSummary, HealthMerge, HealthMergeCandidate, HealthMergeRequest, HealthOccurrence, HealthOccurrenceCreate, HealthOccurrencePatch, HealthQuickAddExtraction, HealthQuickAddResult, HealthSuggestion, HealthTimelineItem, MenstrualCycle, VisitBrief, VisitBriefCreate, VisitBriefPatch, VisitBriefScope } from "../types/health";

export async function listHealthIssues(domain: HealthDomain, params: { date_from?: string; date_to?: string; category?: string; status?: HealthIssueListStatus } = {}) { return (await api.get<HealthIssueSummary[]>("/health/issues", { params: { domain, ...params } })).data; }
export async function getHealthIssue(id: string, params: { date_from?: string; date_to?: string } = {}) { return (await api.get<HealthIssueDetail>(`/health/issues/${id}`, { params })).data; }
export async function findExactHealthIssue(domain: HealthDomain, name: string) { return (await api.get<HealthIssue[]>("/health/issues/match", { params: { domain, name } })).data; }
export async function createHealthOccurrence(payload: HealthOccurrenceCreate) { return (await api.post<HealthQuickAddResult>("/health/occurrences", payload)).data; }
export async function extractHealthQuickAdd(domain: HealthDomain, text: string) { return (await api.post<HealthQuickAddExtraction>("/health/occurrences/extract", { domain, text })).data; }
export async function patchHealthOccurrence(id: string, patch: HealthOccurrencePatch) { return (await api.patch<HealthOccurrence>(`/health/occurrences/${id}`, patch)).data; }
export async function deleteHealthOccurrence(id: string) { await api.delete(`/health/occurrences/${id}`); }
export async function patchHealthIssue(id: string, patch: HealthIssuePatch) { return (await api.patch<HealthIssue>(`/health/issues/${id}`, patch)).data; }
export async function resolveHealthIssue(id: string) { return (await api.post<HealthIssue>(`/health/issues/${id}/resolve`)).data; }
export async function reopenHealthIssue(id: string) { return (await api.post<HealthIssue>(`/health/issues/${id}/reopen`)).data; }
export async function getHealthTimeline(params: { date_from?: string; date_to?: string } = {}) { return (await api.get<HealthTimelineItem[]>("/health/timeline", { params })).data; }
export async function patchHealthAttachment(id: string, patch: HealthAttachmentPatch) { return (await api.patch(`/health/occurrence-attachments/${id}`, patch)).data; }
export async function listMergeCandidates(id: string, params: { date_from?: string; date_to?: string } = {}) { return (await api.get<HealthMergeCandidate[]>(`/health/issues/${id}/merge-candidates`, { params })).data; }
export async function mergeHealthIssue(id: string, payload: HealthMergeRequest) { return (await api.post<HealthMerge>(`/health/issues/${id}/merge`, payload)).data; }
export async function reverseHealthIssueMerge(id: string) { return (await api.post<HealthMerge>(`/health/merges/${id}/reverse`)).data; }
export async function getBleedDays(date_from: string, date_to: string) { return (await api.get<BleedDay[]>("/health/period", { params: { date_from, date_to } })).data; }
export async function putBleedDay(date: string, payload: BleedDayUpsert) { return (await api.put<BleedDay>(`/health/period/${date}`, payload)).data; }
export async function deleteBleedDay(date: string) { await api.delete(`/health/period/${date}`); }
export async function getCycleContext(date_from: string, date_to: string) { return (await api.get<CycleContext>("/health/period/context", { params: { date_from, date_to } })).data; }
export async function startCycle(start_date: string) { return (await api.post<MenstrualCycle>("/health/period/cycles", { start_date })).data; }
export async function endCycle(start_date: string, end_date: string | null) { return (await api.put<MenstrualCycle>(`/health/period/cycles/${start_date}`, { end_date })).data; }
export async function deleteCycle(start_date: string) { await api.delete(`/health/period/cycles/${start_date}`); }
export async function createVisitBrief(payload: VisitBriefCreate) { return (await api.post<VisitBrief>("/health/briefs", payload)).data; }
export async function listVisitBriefs(domain: VisitBriefScope) { return (await api.get<VisitBrief[]>("/health/briefs", { params: { domain } })).data; }
export async function getVisitBrief(id: string) { return (await api.get<VisitBrief>(`/health/briefs/${id}`)).data; }
export async function updateVisitBrief(id: string, patch: VisitBriefPatch) { return (await api.patch<VisitBrief>(`/health/briefs/${id}`, patch)).data; }
export async function regenerateVisitBrief(id: string) { return (await api.post<VisitBrief>(`/health/briefs/${id}/regenerate`)).data; }
export async function confirmHealthSuggestion(id: string, payload: HealthSuggestion) { return (await api.post<{ occurrence: HealthOccurrence }>(`/health/suggestions/${id}/confirm`, payload)).data; }
