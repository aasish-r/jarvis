export type HealthDomain = "physical" | "mental";
export type HealthSourceType = "direct" | "journal";
export type PeriodFlow = "spotting" | "light" | "medium" | "heavy";

export interface HealthAttachment { id: string; attachment_id: string; caption: string | null; body_area_note: string | null; created_at: string; }
export interface HealthOccurrence { id: string; issue_id: string; start_date: string; end_date: string | null; time_of_day: string | null; duration_text: string | null; severity: number | null; body_area: string | null; impact: string | null; accompanying: string | null; user_context: string | null; things_tried: string | null; reported_response: string | null; note: string | null; source_type: HealthSourceType; source_journal_id: string | null; source_suggestion_id: string | null; source_excerpt: string | null; attachments: HealthAttachment[]; created_at: string; updated_at: string; }
export interface PeriodOverlap { reported_days: number; overlap_days: number; overlap_dates: string[]; }
export interface HealthIssue { id: string; domain: HealthDomain; display_name: string; normalized_name: string; primary_category: string; merged_into_id: string | null; created_at: string; updated_at: string; }
export interface HealthIssueSummary extends HealthIssue { first_reported_date: string | null; latest_reported_date: string | null; reported_day_count: number; observed_runs: [string, string][]; period_overlap: PeriodOverlap | null; }
export interface HealthIssueDetail extends HealthIssueSummary { occurrences: HealthOccurrence[]; }
export interface HealthMergeCandidate extends HealthIssueSummary { recent_excerpts: string[]; }
export interface HealthMerge { id: string; source_issue_id: string; destination_issue_id: string; destination_name_before: string; destination_normalized_name_before: string; destination_category_before: string; created_at: string; reversed_at: string | null; }
export type HealthOccurrenceCreate = Omit<Partial<HealthOccurrence>, "id" | "issue_id" | "attachments" | "source_type" | "created_at" | "updated_at"> & { domain: HealthDomain; issue_id?: string; issue_name?: string; category: string; start_date: string; attachment_ids?: string[] };
export type HealthOccurrencePatch = Partial<Pick<HealthOccurrence, "start_date" | "end_date" | "time_of_day" | "duration_text" | "severity" | "body_area" | "impact" | "accompanying" | "user_context" | "things_tried" | "reported_response" | "note">>;
export interface HealthMergeRequest { destination_issue_id: string; canonical_name: string; primary_category: string; }
export interface BleedDay { id: string; date: string; flow: PeriodFlow; note: string | null; created_at: string; updated_at: string; }
export interface BleedDayUpsert { date: string; flow: PeriodFlow; note?: string | null; }
export interface VisitBrief { id: string; domain: HealthDomain; title: string | null; appointment_date: string | null; date_from: string; date_to: string; issue_ids: string[]; include_period_overlap: boolean; include_interventions: boolean; include_excerpts: boolean; excerpt_occurrence_ids: string[]; image_attachment_ids: string[]; help_note: string | null; content_text: string; created_at: string; updated_at: string; }
export type VisitBriefCreate = Omit<VisitBrief, "id" | "content_text" | "created_at" | "updated_at">;
export type VisitBriefPatch = Partial<Omit<VisitBriefCreate, "domain">> & { content_text?: string | null };
export interface HealthSuggestion { domain: HealthDomain; issue_name?: string; category?: string; start_date?: string; source_excerpt?: string; }
