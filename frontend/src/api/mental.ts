import api from "./client";
import type {
  FocusDay,
  FocusPeriod,
  FocusTargetAccept,
  FocusTargetAccepted,
  FocusWeek,
  MentalFocusDashboard,
  MentalFocusOverview,
} from "../types/mental";

export async function getMentalFocusOverview(
  date: string,
  weeks = 2,
): Promise<MentalFocusOverview> {
  const res = await api.get<MentalFocusOverview>("/mental/focus-overview", {
    params: { date, weeks },
  });
  return res.data;
}

export async function getMentalFocusDashboard(
  date: string,
): Promise<MentalFocusDashboard> {
  const res = await api.get<MentalFocusDashboard>("/mental/focus-dashboard", {
    params: { date },
  });
  return res.data;
}

/** The Focus page for the week or month containing `start` (#557). */
export async function getFocusWeek(
  start: string,
  period: FocusPeriod,
): Promise<FocusWeek> {
  const res = await api.get<FocusWeek>("/mental/focus-week", {
    params: { start, period },
  });
  return res.data;
}

/** The Focus Day view for one local day (any day, not just today). */
export async function getFocusDay(date: string): Promise<FocusDay> {
  const res = await api.get<FocusDay>("/mental/focus-day", {
    params: { date },
  });
  return res.data;
}

/** Accept the offered target change; edits the focus-target Memory rule. */
export async function acceptFocusTarget(
  body: FocusTargetAccept,
): Promise<FocusTargetAccepted> {
  const res = await api.post<FocusTargetAccepted>(
    "/mental/target/accept",
    body,
  );
  return res.data;
}
