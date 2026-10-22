import api from "./client";

export interface InAppNotification {
  id: string;
  kind: string;
  title: string;
  body: string;
  deep_link: string | null;
  created_at: string;
  read_at: string | null;
}

export interface NotificationChannel {
  id: string;
  kind: "web_push" | "fcm";
  platform: string | null;
  created_at: string;
}

export interface EnrollChannelBody {
  kind: "web_push" | "fcm";
  token: string;
  platform?: string;
}

export async function enrollChannel(
  body: EnrollChannelBody,
): Promise<NotificationChannel> {
  const response = await api.post<NotificationChannel>(
    "/notifications/enroll",
    body,
  );
  return response.data;
}

export async function listChannels(): Promise<NotificationChannel[]> {
  const response = await api.get<NotificationChannel[]>(
    "/notifications/channels",
  );
  return response.data;
}

export async function removeChannel(id: string): Promise<void> {
  await api.delete(`/notifications/channels/${id}`);
}

export async function getVapidPublicKey(): Promise<{ public_key: string }> {
  const response = await api.get<{ public_key: string }>(
    "/notifications/vapid-public-key",
  );
  return response.data;
}

export async function listInbox(): Promise<InAppNotification[]> {
  const response = await api.get<InAppNotification[]>("/notifications/inbox");
  return response.data;
}

export async function markRead(id: string): Promise<InAppNotification> {
  const response = await api.post<InAppNotification>(
    `/notifications/${id}/read`,
  );
  return response.data;
}

export async function dismiss(id: string): Promise<InAppNotification> {
  const response = await api.post<InAppNotification>(
    `/notifications/${id}/dismiss`,
  );
  return response.data;
}
