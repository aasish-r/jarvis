import type { UserProfile } from "../types/profile";
import api from "./client";

export async function getProfile(): Promise<UserProfile> {
  const res = await api.get<UserProfile>("/profile");
  return res.data;
}

export async function putProfile(
  body: Partial<UserProfile>,
): Promise<UserProfile> {
  const res = await api.put<UserProfile>("/profile", body);
  return res.data;
}
