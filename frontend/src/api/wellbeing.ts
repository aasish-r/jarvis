import api from "./client";

export interface WellbeingDevice {
  id: string;
  name: string;
  created_at: string;
  last_seen_at: string | null;
  revoked_at: string | null;
}

export interface WellbeingTrackedDomain {
  /** Always sent by the server; optional only for fixtures that predate #557. */
  id?: string;
  domain: string | null;
  kind: string;
  app_package: string | null;
  /** `professional` means "used for work": it never pauses during focus. */
  category: string;
  enabled: boolean;
  capture_titles: boolean;
  /**
   * Pause during focus (#557). Category `professional` never pauses regardless.
   * Always sent by the server; absent (older fixtures) reads as true.
   */
  pause_enabled?: boolean;
  created_at?: string;
}

export interface WellbeingLinkResponse {
  code: string;
  expires_at: string;
}

export interface WellbeingSummaryDomain {
  domain: string | null;
  platform: string | null;
  app_package: string | null;
  category: string;
  active_seconds: number;
  opens: number;
  scroll_bursts: number;
}

export interface WellbeingSummaryCategory {
  category: string;
  active_seconds: number;
  opens: number;
}

export interface WellbeingSummaryHour {
  hour: number;
  active_seconds: number;
}

export interface WellbeingSummary {
  range: { start: string; end: string };
  totals: { active_seconds: number; opens: number; scroll_bursts: number };
  by_domain: WellbeingSummaryDomain[];
  by_category: WellbeingSummaryCategory[];
  by_hour: WellbeingSummaryHour[];
  top_distractions: {
    domain: string | null;
    platform: string | null;
    app_package: string | null;
    active_seconds: number;
    top_titles: string[];
  }[];
}

export async function generateLinkCode(): Promise<WellbeingLinkResponse> {
  const res = await api.post<WellbeingLinkResponse>("/wellbeing/link");
  return res.data;
}

export async function listDevices(): Promise<WellbeingDevice[]> {
  const res = await api.get<WellbeingDevice[]>("/wellbeing/devices");
  return res.data;
}

export async function revokeDevice(id: string): Promise<void> {
  await api.delete(`/wellbeing/devices/${id}`);
}

export async function listDomains(
  kind?: "web" | "android",
): Promise<WellbeingTrackedDomain[]> {
  const res = await api.get<WellbeingTrackedDomain[]>("/wellbeing/domains", {
    params: kind ? { kind } : undefined,
  });
  return res.data;
}

export interface UpsertDomainPayload {
  domain?: string | null;
  kind?: string;
  app_package?: string | null;
  category?: string;
  enabled?: boolean;
  capture_titles?: boolean;
  /** Turn the focus pause on or off for this app or site (#557). */
  pause_enabled?: boolean;
}

export async function upsertDomain(
  payload: UpsertDomainPayload,
): Promise<WellbeingTrackedDomain> {
  const res = await api.post<WellbeingTrackedDomain>(
    "/wellbeing/domains",
    payload,
  );
  return res.data;
}

export async function deleteDomain(identifier: string): Promise<void> {
  // Shared delete route handles both web domains and Android package names.
  await api.delete(`/wellbeing/domains/${encodeURIComponent(identifier)}`);
}

export async function getSummary(
  startDate: string,
  endDate: string,
  groupBy?: "domain" | "category" | "hour",
): Promise<WellbeingSummary> {
  const res = await api.get<WellbeingSummary>("/wellbeing/summary", {
    params: { start_date: startDate, end_date: endDate, group_by: groupBy },
  });
  return res.data;
}

export interface WellbeingTodayWidgetDomain {
  domain: string | null;
  platform?: string | null;
  app_package?: string | null;
  category: string;
  active_seconds: number;
}

export interface WellbeingTodayWidget {
  active_seconds: number;
  opens: number;
  top_domains: WellbeingTodayWidgetDomain[];
  by_hour: number[];
  has_data: boolean;
}

export interface WellbeingWipeResponse {
  deleted: {
    events: number;
    rollups: number;
    tracked_domains: number;
    link_tokens: number;
    devices: number;
  };
}

export async function wipeAllData(): Promise<WellbeingWipeResponse> {
  const res = await api.post<WellbeingWipeResponse>("/wellbeing/wipe");
  return res.data;
}
