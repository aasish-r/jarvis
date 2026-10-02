export type EvidencePolarity = "followed" | "drifted" | "noticed";

export interface EvidenceCounts {
  followed: number;
  drifted: number;
  noticed: number;
}

export interface LearningEvidence {
  id: string;
  learning_id: string;
  user_id: string;
  input_source_id: string | null;
  occurred_on: string;
  polarity: EvidencePolarity;
  summary: string;
  quote: string | null;
  created_at: string;
}

/** Dated evidence plus the title of the lesson it belongs to (calendar reads). */
export interface LearningEvidenceWithLearning extends LearningEvidence {
  learning_title: string;
}

export interface Learning {
  id: string;
  user_id: string;
  title: string;
  lesson: string;
  trigger_pattern: string | null;
  reframe: string | null;
  jarvis_reminder: string | null;
  tags: string[];
  status: string;
  evidence_counts: EvidenceCounts;
  created_at: string;
  updated_at: string;
}

export interface LearningDetail extends Learning {
  evidence: LearningEvidence[];
}

export interface LearningCreate {
  title: string;
  lesson: string;
  trigger_pattern?: string | null;
  reframe?: string | null;
  jarvis_reminder?: string | null;
  tags?: string[];
}

export type LearningPatch = Partial<LearningCreate> & {
  status?: "active" | "archived";
};

export interface LearningEvidenceCreate {
  occurred_on: string;
  polarity: EvidencePolarity;
  summary: string;
  quote?: string | null;
  input_source_id?: string | null;
}
