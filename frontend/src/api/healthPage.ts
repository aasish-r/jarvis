import api, { awaitReconciled } from "./client";
import { profileParams } from "./health";
import type {
  HealthCardPlacement,
  HealthDay,
  HealthPage,
} from "../types/healthPage";

/** The Health page read model (#555). `profileUserId` is unset for your own record. */
export async function getHealthPage(
  profileUserId?: string,
): Promise<HealthPage> {
  const response = await api.get<HealthPage>("/health/page", {
    params: profileParams(profileUserId),
  });
  return response.data;
}

/**
 * Everything logged on one day plus its week strip (#581). `day` is an ISO date;
 * omitted means the record's today.
 */
export async function getHealthDay(
  day: string | undefined,
  profileUserId?: string,
): Promise<HealthDay> {
  const response = await api.get<HealthDay>("/health/page/day", {
    params: { ...profileParams(profileUserId), ...(day ? { day } : {}) },
  });
  return response.data;
}

/** Pin to top / Hide one card; the arrangement is the viewer's own, per record. */
export async function placeHealthCard(
  key: string,
  placement: HealthCardPlacement,
  profileUserId?: string,
): Promise<void> {
  const response = await api.put<void>(
    `/health/page/cards/${encodeURIComponent(key)}`,
    placement,
    { params: profileParams(profileUserId) },
  );
  await awaitReconciled(response);
}
