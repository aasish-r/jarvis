import api from "./client";

export type GCalConnectionStatus =
  | "active"
  | "reauth_required"
  | "revoked"
  | "disconnected";

export interface GCalConnection {
  status: GCalConnectionStatus;
  email: string | null;
  connected_at: string | null;
  last_pinged_at: string | null;
}

export type GCalAccessRole = "owner" | "writer" | "reader" | "freeBusyReader";

export interface GCalCalendar {
  id: string;
  summary: string;
  access_role: GCalAccessRole;
  is_primary: boolean;
  background_color: string | null;
  selected: boolean;
}

export async function getConnectAuthUrl(): Promise<string> {
  const res = await api.get<{ auth_url: string }>("/gcal/connect");
  return res.data.auth_url;
}

export async function getConnection(): Promise<GCalConnection> {
  const res = await api.get<GCalConnection>("/gcal/connection");
  return res.data;
}

export async function listCalendars(): Promise<GCalCalendar[]> {
  const res = await api.get<GCalCalendar[]>("/gcal/calendars");
  return res.data;
}

export async function saveCalendarSelection(
  calendarIds: string[],
): Promise<void> {
  await api.put("/gcal/calendars/selection", { calendar_ids: calendarIds });
}

export async function disconnectGCal(): Promise<void> {
  await api.delete("/gcal/connection");
}
