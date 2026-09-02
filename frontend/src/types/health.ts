export type HealthDomain = "physical" | "mental";
export type HealthIssueStatus = "open" | "resolved";
export type HealthIssueListStatus = HealthIssueStatus | "all";
export type VisitBriefScope = HealthDomain | "combined";
export type HealthSourceType = "direct" | "journal";
export type PeriodFlow = "spotting" | "light" | "medium" | "heavy";
export type HealthAccessRole = "viewer" | "contributor" | "manager";
export type PeriodAccessRole = "none" | HealthAccessRole;
export type HealthProfileRole = "owner" | HealthAccessRole;
export interface HealthProfile { user_id: string; name: string; role: HealthProfileRole; period_role: PeriodAccessRole; }
export interface HealthAccess { id: string; owner_user_id: string; member_user_id: string; owner_name: string; member_name: string; role: HealthAccessRole; period_role: PeriodAccessRole; status: "pending" | "active"; invited_at: string; accepted_at: string | null; revoked_at: string | null; }
export interface HealthAccessSubmission { status: "accepted"; }

export const HEALTH_CATEGORIES: Record<HealthDomain, readonly string[]> = {
  physical: ["Pain", "Digestive", "Breathing", "Skin", "Neurological", "Sleep and energy", "Reproductive and period", "Other"],
  mental: ["Anxiety and stress", "Mood and emotions", "Sleep", "Energy and motivation", "Attention and thought", "Other"],
};

export interface HealthAttachment { id: string; attachment_id: string; caption: string | null; body_area_note: string | null; created_at: string; }
export interface HealthRecordAuthor { id: string; name: string; }
export interface HealthOccurrence { id: string; issue_id: string; start_date: string; end_date: string | null; time_of_day: string | null; duration_text: string | null; severity: number | null; body_area: string | null; impact: string | null; accompanying: string | null; user_context: string | null; things_tried: string | null; reported_response: string | null; note: string | null; source_type: HealthSourceType; source_journal_id: string | null; source_suggestion_id: string | null; source_excerpt: string | null; recorded_by?: HealthRecordAuthor; attachments: HealthAttachment[]; created_at: string; updated_at: string; }
export interface PeriodOverlap { reported_days: number; overlap_days: number; overlap_dates: string[]; }
export interface HealthIssue { id: string; domain: HealthDomain; display_name: string; normalized_name: string; primary_category: string; merged_into_id: string | null; status?: HealthIssueStatus; resolved_at?: string | null; created_at: string; updated_at: string; }
export interface HealthIssueSummary extends HealthIssue { first_reported_date: string | null; latest_reported_date: string | null; reported_day_count: number; observed_runs: [string, string][]; period_overlap: PeriodOverlap | null; }
export interface HealthIssueDetail extends HealthIssueSummary { occurrences: HealthOccurrence[]; }
export interface HealthMergeCandidate extends HealthIssueSummary { recent_excerpts: string[]; }
export interface HealthMerge { id: string; source_issue_id: string; destination_issue_id: string; destination_name_before: string; destination_normalized_name_before: string; destination_category_before: string; created_at: string; reversed_at: string | null; }
export interface HealthOccurrenceCreate { domain: HealthDomain; issue_id?: string | null; issue_name?: string | null; category?: string; merge_resolution?: "separate"; start_date: string; end_date?: string | null; time_of_day?: string | null; duration_text?: string | null; severity?: number | null; body_area?: string | null; impact?: string | null; accompanying?: string | null; user_context?: string | null; things_tried?: string | null; reported_response?: string | null; note?: string | null; attachment_ids?: string[]; }
export interface HealthQuickAddExtraction { issue_name: string; category: string | null; start_date: string | null; end_date: string | null; time_of_day: string | null; duration_text: string | null; severity: number | null; body_area: string | null; impact: string | null; accompanying: string | null; user_context: string | null; things_tried: string | null; reported_response: string | null; note: string | null; }
export interface HealthQuickAddReview { status: "review"; candidate: Pick<HealthIssue, "id" | "display_name">; }
export interface HealthQuickAddSaved { status: "saved"; issue: HealthIssue; occurrence: HealthOccurrence; merge: HealthMerge | null; }
export type HealthQuickAddResult = HealthQuickAddReview | HealthQuickAddSaved;
export type HealthOccurrencePatch = Partial<Omit<HealthOccurrenceCreate, "domain" | "issue_id" | "issue_name" | "category" | "attachment_ids">>;
export interface HealthIssuePatch { display_name?: string | null; primary_category?: string | null; }
export interface HealthAttachmentPatch { caption: string | null; body_area_note: string | null; }
export interface HealthOccurrenceTimelineItem { item_type: "occurrence"; occurrence_id: string; issue_id: string; issue_name: string; domain: HealthDomain; start_date: string; end_date: string | null; severity: number | null; context: string | null; issue_status: HealthIssueStatus; recorded_by?: HealthRecordAuthor; cycle_timing?: string | null; }
export interface HealthPeriodTimelineItem { item_type: "period"; period_id: string; start_date: string; end_date: string | null; flow_summary?: string | null; recorded_by?: HealthRecordAuthor; }
export type HealthTimelineItem = HealthOccurrenceTimelineItem | HealthPeriodTimelineItem;
export interface HealthMergeRequest { destination_issue_id: string; canonical_name: string; primary_category: string; }
export interface BleedDay { id: string; date: string; flow: PeriodFlow; note: string | null; created_at: string; updated_at: string; }
export interface BleedDayUpsert { date: string; flow: PeriodFlow; note?: string | null; }
export interface MenstrualCycle { id: string; start_date: string; end_date: string | null; created_at: string; updated_at: string; }
export interface CycleContext { label: string | null; confidence: "building" | "estimated"; estimated_next_start: string | null; cycles: MenstrualCycle[]; }
export interface VisitBrief { id: string; domain: VisitBriefScope; title: string | null; appointment_date: string | null; date_from: string; date_to: string; issue_ids: string[]; include_period_overlap: boolean; include_interventions: boolean; include_excerpts: boolean; excerpt_occurrence_ids: string[]; image_attachment_ids: string[]; help_note: string | null; content_text: string; created_at: string; updated_at: string; }
export interface VisitBriefCreate { domain: VisitBriefScope; title?: string | null; appointment_date?: string | null; date_from: string; date_to: string; issue_ids: string[]; include_period_overlap?: boolean; include_interventions?: boolean; include_excerpts?: boolean; excerpt_occurrence_ids?: string[]; image_attachment_ids?: string[]; help_note?: string | null; }
export interface VisitBriefPatch { title?: string | null; appointment_date?: string | null; date_from?: string | null; date_to?: string | null; issue_ids?: string[] | null; include_period_overlap?: boolean | null; include_interventions?: boolean | null; include_excerpts?: boolean | null; excerpt_occurrence_ids?: string[] | null; image_attachment_ids?: string[] | null; help_note?: string | null; content_text?: string | null; }
export type HealthSuggestion = Omit<HealthOccurrenceCreate, "start_date"> & { start_date?: string | null; source_excerpt?: string | null };
