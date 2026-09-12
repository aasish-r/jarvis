// ---- Guidelines API types ----

export type GuidelineStatus = "active" | "archived";

export interface Guideline {
  id: string;
  user_id: string;
  kind: string;
  text: string;
  is_hard: boolean;
  dow_mask: string;
  status: GuidelineStatus;
  params: { kind: "generic"; text: string };
  created_at: string;
  updated_at: string;
}

export interface GuidelineCreate {
  text: string;
  is_hard?: boolean;
  dow_mask?: string;
}

export interface GuidelinePatch {
  text?: string;
  is_hard?: boolean;
  dow_mask?: string;
  status?: GuidelineStatus;
}
