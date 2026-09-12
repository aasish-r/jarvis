import api from "./client";
import type { HealthAccess, HealthAccessRole, HealthAccessSubmission, HealthAttachmentPatch, HealthConnectRail, HealthDomain, HealthIssue, HealthIssueDetail, HealthIssueListStatus, HealthIssuePatch, HealthIssueStatus, HealthIssueSummary, HealthMerge, HealthMergeCandidate, HealthMergeRequest, HealthOccurrence, HealthOccurrenceCreate, HealthOccurrencePatch, HealthProfile, HealthProfileRole, HealthQuickAddExtraction, HealthQuickAddResult, HealthSuggestion, HealthTimelineItem, PeriodAccessRole, VisitBrief, VisitBriefCreate, VisitBriefPatch, VisitBriefScope } from "../types/health";

export function profileParams(profileUserId?: string) { return profileUserId ? { profile_user_id: profileUserId } : undefined; }
export function sharedProfileAccessChanged(error: unknown, profileUserId?: string) { return Boolean(profileUserId && typeof error === "object" && error !== null && "response" in error && (error as { response?: { status?: number } }).response?.status === 404); }
export function healthErrorMessage(error: unknown, profileUserId?: string) { return sharedProfileAccessChanged(error, profileUserId) ? "Access changed. Choose another profile." : "Couldn’t save"; }

type IssueListParams = { date_from?: string; date_to?: string; category?: string; status?: HealthIssueListStatus };
type DateRangeParams = { date_from?: string; date_to?: string };
type TimelineParams = { date_from?: string; date_to?: string; status?: HealthIssueStatus };

// Binds the selected health profile once: every returned call already carries the
// `profile_user_id` query param when a shared profile is selected. Consumers read
// the scoping from HealthProfileContext via `useHealthApi()` instead of threading
// a trailing `profileUserId` argument through hooks and components.
export function createHealthApi(profileUserId?: string) {
  const scope = profileParams(profileUserId);
  return {
    profileUserId,
    listHealthIssues: (domain: HealthDomain, params: IssueListParams = {}) => api.get<HealthIssueSummary[]>("/health/issues", { params: { domain, ...params, ...scope } }).then((response) => response.data),
    getHealthIssue: (id: string, params: DateRangeParams = {}) => api.get<HealthIssueDetail>(`/health/issues/${id}`, { params: { ...params, ...scope } }).then((response) => response.data),
    findExactHealthIssue: (domain: HealthDomain, name: string) => api.get<HealthIssue[]>("/health/issues/match", { params: { domain, name, ...scope } }).then((response) => response.data),
    createHealthOccurrence: (payload: HealthOccurrenceCreate) => api.post<HealthQuickAddResult>("/health/occurrences", payload, { params: scope }).then((response) => response.data),
    extractHealthQuickAdd: (domain: HealthDomain, text: string) => api.post<HealthQuickAddExtraction>("/health/occurrences/extract", { domain, text }, { params: scope }).then((response) => response.data),
    patchHealthOccurrence: (id: string, patch: HealthOccurrencePatch) => api.patch<HealthOccurrence>(`/health/occurrences/${id}`, patch, { params: scope }).then((response) => response.data),
    deleteHealthOccurrence: async (id: string) => { await api.delete(`/health/occurrences/${id}`, { params: scope }); },
    patchHealthIssue: (id: string, patch: HealthIssuePatch) => api.patch<HealthIssue>(`/health/issues/${id}`, patch, { params: scope }).then((response) => response.data),
    resolveHealthIssue: (id: string) => api.post<HealthIssue>(`/health/issues/${id}/resolve`, undefined, { params: scope }).then((response) => response.data),
    reopenHealthIssue: (id: string) => api.post<HealthIssue>(`/health/issues/${id}/reopen`, undefined, { params: scope }).then((response) => response.data),
    getHealthTimeline: (params: TimelineParams = {}) => api.get<HealthTimelineItem[]>("/health/timeline", { params: { ...params, ...scope } }).then((response) => response.data),
    patchHealthAttachment: (id: string, patch: HealthAttachmentPatch) => api.patch(`/health/occurrence-attachments/${id}`, patch, { params: scope }).then((response) => response.data),
    listMergeCandidates: (id: string, params: DateRangeParams = {}) => api.get<HealthMergeCandidate[]>(`/health/issues/${id}/merge-candidates`, { params: { ...params, ...scope } }).then((response) => response.data),
    mergeHealthIssue: (id: string, payload: HealthMergeRequest) => api.post<HealthMerge>(`/health/issues/${id}/merge`, payload, { params: scope }).then((response) => response.data),
    reverseHealthIssueMerge: (id: string) => api.post<HealthMerge>(`/health/merges/${id}/reverse`, undefined, { params: scope }).then((response) => response.data),
    getHealthConnectRail: (date_from: string, date_to: string) => api.get<HealthConnectRail>("/health-connect/rail", { params: { date_from, date_to, ...scope } }).then((response) => response.data),
    createVisitBrief: (payload: VisitBriefCreate) => api.post<VisitBrief>("/health/briefs", payload, { params: scope }).then((response) => response.data),
    listVisitBriefs: (domain: VisitBriefScope) => api.get<VisitBrief[]>("/health/briefs", { params: { domain, ...scope } }).then((response) => response.data),
    getVisitBrief: (id: string) => api.get<VisitBrief>(`/health/briefs/${id}`, { params: scope }).then((response) => response.data),
    updateVisitBrief: (id: string, patch: VisitBriefPatch) => api.patch<VisitBrief>(`/health/briefs/${id}`, patch, { params: scope }).then((response) => response.data),
    regenerateVisitBrief: (id: string) => api.post<VisitBrief>(`/health/briefs/${id}/regenerate`, undefined, { params: scope }).then((response) => response.data),
    confirmHealthSuggestion: (id: string, payload: HealthSuggestion) => api.post<{ occurrence: HealthOccurrence }>(`/health/suggestions/${id}/confirm`, payload, { params: scope }).then((response) => response.data),
    errorMessage: (error: unknown) => healthErrorMessage(error, profileUserId),
  };
}

export type HealthApi = ReturnType<typeof createHealthApi>;

export async function listHealthProfiles() { const profiles = (await api.get<{ id: string; name: string; role: HealthProfileRole; period_role: PeriodAccessRole }[]>("/health/profiles")).data; return profiles.map((profile): HealthProfile => ({ user_id: profile.id, name: profile.name, role: profile.role, period_role: profile.period_role })); }
export async function listHealthAccess() { return (await api.get<HealthAccess[]>("/health/access")).data; }
export async function inviteHealthAccess(email: string, role: HealthAccessRole, periodRole: PeriodAccessRole = "none") { return (await api.post<HealthAccess | HealthAccessSubmission>("/health/access", { email, role, period_role: periodRole })).data; }
export async function updateHealthAccessRole(id: string, role: HealthAccessRole, periodRole?: PeriodAccessRole) { return (await api.patch<HealthAccess>(`/health/access/${id}`, { role, ...(periodRole === undefined ? {} : { period_role: periodRole }) })).data; }
export async function revokeHealthAccess(id: string) { await api.delete(`/health/access/${id}`); }
export async function listHealthInvitations() { return (await api.get<HealthAccess[]>("/health/access/invitations")).data; }
export async function acceptHealthInvitation(id: string) { return (await api.post<HealthAccess>(`/health/access/invitations/${id}/accept`)).data; }

// Compatibility wrappers: retained so unscoped or legacy call sites can still
// pass an explicit `profileUserId`. New code should use `createHealthApi` /
// `useHealthApi()` instead.
export function listHealthIssues(domain: HealthDomain, params: IssueListParams = {}, profileUserId?: string) { return createHealthApi(profileUserId).listHealthIssues(domain, params); }
export function getHealthIssue(id: string, params: DateRangeParams = {}, profileUserId?: string) { return createHealthApi(profileUserId).getHealthIssue(id, params); }
export function findExactHealthIssue(domain: HealthDomain, name: string, profileUserId?: string) { return createHealthApi(profileUserId).findExactHealthIssue(domain, name); }
export function createHealthOccurrence(payload: HealthOccurrenceCreate, profileUserId?: string) { return createHealthApi(profileUserId).createHealthOccurrence(payload); }
export function extractHealthQuickAdd(domain: HealthDomain, text: string, profileUserId?: string) { return createHealthApi(profileUserId).extractHealthQuickAdd(domain, text); }
export function patchHealthOccurrence(id: string, patch: HealthOccurrencePatch, profileUserId?: string) { return createHealthApi(profileUserId).patchHealthOccurrence(id, patch); }
export function deleteHealthOccurrence(id: string, profileUserId?: string) { return createHealthApi(profileUserId).deleteHealthOccurrence(id); }
export function patchHealthIssue(id: string, patch: HealthIssuePatch, profileUserId?: string) { return createHealthApi(profileUserId).patchHealthIssue(id, patch); }
export function resolveHealthIssue(id: string, profileUserId?: string) { return createHealthApi(profileUserId).resolveHealthIssue(id); }
export function reopenHealthIssue(id: string, profileUserId?: string) { return createHealthApi(profileUserId).reopenHealthIssue(id); }
export function getHealthTimeline(params: TimelineParams = {}, profileUserId?: string) { return createHealthApi(profileUserId).getHealthTimeline(params); }
export function patchHealthAttachment(id: string, patch: HealthAttachmentPatch, profileUserId?: string) { return createHealthApi(profileUserId).patchHealthAttachment(id, patch); }
export function listMergeCandidates(id: string, params: DateRangeParams = {}, profileUserId?: string) { return createHealthApi(profileUserId).listMergeCandidates(id, params); }
export function mergeHealthIssue(id: string, payload: HealthMergeRequest, profileUserId?: string) { return createHealthApi(profileUserId).mergeHealthIssue(id, payload); }
export function reverseHealthIssueMerge(id: string, profileUserId?: string) { return createHealthApi(profileUserId).reverseHealthIssueMerge(id); }
export function getHealthConnectRail(date_from: string, date_to: string, profileUserId?: string) { return createHealthApi(profileUserId).getHealthConnectRail(date_from, date_to); }
export function createVisitBrief(payload: VisitBriefCreate, profileUserId?: string) { return createHealthApi(profileUserId).createVisitBrief(payload); }
export function listVisitBriefs(domain: VisitBriefScope, profileUserId?: string) { return createHealthApi(profileUserId).listVisitBriefs(domain); }
export function getVisitBrief(id: string, profileUserId?: string) { return createHealthApi(profileUserId).getVisitBrief(id); }
export function updateVisitBrief(id: string, patch: VisitBriefPatch, profileUserId?: string) { return createHealthApi(profileUserId).updateVisitBrief(id, patch); }
export function regenerateVisitBrief(id: string, profileUserId?: string) { return createHealthApi(profileUserId).regenerateVisitBrief(id); }
export function confirmHealthSuggestion(id: string, payload: HealthSuggestion, profileUserId?: string) { return createHealthApi(profileUserId).confirmHealthSuggestion(id, payload); }
