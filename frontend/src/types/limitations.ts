export interface Limitation {
  id: string;
  intent: string;
  normalized_intent: string;
  capability_key: string | null;
  count: number;
  status: string;
  first_seen_at: string;
  last_seen_at: string;
  closed_at: string | null;
}
