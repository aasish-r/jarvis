export interface JournalSaveResponse {
  input_source_id: string;
  saved_at: string;
}

export interface JournalEntry {
  input_source_id: string;
  text: string;
  date: string;
  extraction_status: string;
  saved_at: string;
}

export interface ExtractResponse {
  suggestion_count: number;
}

export interface DailyReflection {
  id: string;
  date: string;
  narrative: string;
  reflection_question: string;
  push_level_used: number;
  generated_at: string;
}

export interface WeeklyPattern {
  observation: string;
}

export interface WeeklyWellbeingCategory {
  category: string;
  active_seconds: number;
  opens: number;
}

export interface WeeklyWellbeingDistraction {
  domain: string;
  minutes: number;
}

export interface WeeklyWellbeing {
  active_minutes: number;
  by_category: WeeklyWellbeingCategory[];
  top_distractions: WeeklyWellbeingDistraction[];
}

export interface WeeklySummary {
  id: string;
  week_start: string;
  narrative: string;
  patterns: WeeklyPattern[];
  wins: string[] | null;
  promises: Array<{ text: string; source_date: string }>;
  reflection_question: string;
  push_level_used: number;
  generated_at: string;
  wellbeing_week: WeeklyWellbeing | null;
}

export interface WeeklySummaryPreview {
  week_start: string;
  week_end: string;
  narrative_preview: string;
  generated_at: string;
}

export interface MonthlyReflection {
  id: string;
  month_start: string;
  narrative: string;
  reflection_question: string;
  push_level_used: number;
  generated_at: string;
}

export interface MonthlyReflectionPreview {
  month_start: string;
  generated_at: string;
}
