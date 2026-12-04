// Fetch wrappers for the Jarvis wellbeing API.
//
// Reads jarvis_url + device_token from chrome.storage.local. Throws ApiError
// on non-2xx responses so callers can branch on status (e.g. 410 = expired
// pairing code).

import { getDeviceToken, getJarvisUrl } from "./storage";

export class ApiError extends Error {
  status: number;
  body: string;
  constructor(status: number, body: string) {
    super(`Jarvis API error ${status}: ${body || "(empty body)"}`);
    this.status = status;
    this.body = body;
  }
}

export type WellbeingEvent = {
  event_type:
    | "tab_opened"
    | "tab_focused"
    | "tab_blurred"
    | "tab_closed"
    | "scroll_burst"
    | "idle_30s";
  domain: string;
  title?: string | null;
  occurred_at: string; // ISO UTC
  data?: Record<string, unknown> | null;
};

export type ExchangeResponse = {
  device_id: string;
  token: string;
};

export type ConfigResponse = {
  tracked_domains: string[];
  flush_interval_seconds: number;
  capture_titles: boolean;
  capture_incognito: boolean;
};

export type IngestResponse = {
  accepted: number;
  skipped: number;
};

function joinUrl(base: string, path: string): string {
  const trimmedBase = base.replace(/\/+$/, "");
  const trimmedPath = path.startsWith("/") ? path : `/${path}`;
  return `${trimmedBase}${trimmedPath}`;
}

async function readBody(res: Response): Promise<string> {
  try {
    return await res.text();
  } catch {
    return "";
  }
}

/**
 * POST /api/wellbeing/exchange — no auth. Trades a 6-char pairing code
 * for a long-lived device token.
 */
export async function exchange(
  jarvisUrl: string,
  code: string,
  deviceName: string,
): Promise<ExchangeResponse> {
  const res = await fetch(joinUrl(jarvisUrl, "/api/wellbeing/exchange"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code, device_name: deviceName }),
  });
  if (!res.ok) {
    throw new ApiError(res.status, await readBody(res));
  }
  return (await res.json()) as ExchangeResponse;
}

/**
 * POST /api/wellbeing/events — device-token auth. Batch ingest.
 */
export async function postEvents(
  events: WellbeingEvent[],
): Promise<IngestResponse> {
  const url = await getJarvisUrl();
  const token = await getDeviceToken();
  if (!url || !token) {
    throw new ApiError(0, "Not connected — missing jarvis_url or device_token");
  }
  const res = await fetch(joinUrl(url, "/api/wellbeing/events"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ events }),
  });
  if (!res.ok) {
    throw new ApiError(res.status, await readBody(res));
  }
  return (await res.json()) as IngestResponse;
}

/**
 * GET /api/wellbeing/config — device-token auth. Returns current allowlist
 * + flush interval + privacy flags.
 */
export async function getConfig(): Promise<ConfigResponse> {
  const url = await getJarvisUrl();
  const token = await getDeviceToken();
  if (!url || !token) {
    throw new ApiError(0, "Not connected — missing jarvis_url or device_token");
  }
  const res = await fetch(joinUrl(url, "/api/wellbeing/config"), {
    method: "GET",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) {
    throw new ApiError(res.status, await readBody(res));
  }
  return (await res.json()) as ConfigResponse;
}

// ─── the pause (#557) ──────────────────────────────────────────────────────

export type PauseWindow = {
  time_block_id: string;
  title: string;
  starts_at: string; // ISO UTC
  ends_at: string; // ISO UTC
  source: "planned" | "session";
};

export type PauseTrackedItem = {
  id: string;
  kind: "web" | "android";
  domain: string | null;
  app_package: string | null;
  label: string;
  pauses: boolean;
};

export type PauseContext = {
  now: string;
  running: PauseWindow | null;
  minutes_left: number | null;
  windows: PauseWindow[];
  change: string | null;
  shortcuts: string[];
  tracked: PauseTrackedItem[];
  open_minutes: number;
};

export type PauseOutcome = "back" | "skip" | "answered";

export type PauseRequest = {
  outcome: PauseOutcome;
  platform: "web";
  domain: string;
  time_block_id?: string | null;
  occurred_at?: string;
  answer?: string;
  shortcut?: string;
};

export type PauseReply = {
  headline: string;
  body: string;
  action: { kind: "split_task"; task_id: string; task_title: string } | null;
};

export type PauseResponse = {
  id: string;
  outcome: PauseOutcome;
  reply: PauseReply | null;
  theme: string | null;
  open_minutes: number;
};

async function authed(): Promise<{ url: string; token: string }> {
  const url = await getJarvisUrl();
  const token = await getDeviceToken();
  if (!url || !token) {
    throw new ApiError(0, "Not connected — missing jarvis_url or device_token");
  }
  return { url, token };
}

/** GET /api/mental/pause/context — device-token auth. */
export async function getPauseContext(): Promise<PauseContext> {
  const { url, token } = await authed();
  const res = await fetch(joinUrl(url, "/api/mental/pause/context"), {
    method: "GET",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) throw new ApiError(res.status, await readBody(res));
  return (await res.json()) as PauseContext;
}

/** POST /api/mental/pause — device-token auth. Records the owner's choice. */
export async function postPause(body: PauseRequest): Promise<PauseResponse> {
  const { url, token } = await authed();
  const res = await fetch(joinUrl(url, "/api/mental/pause"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new ApiError(res.status, await readBody(res));
  return (await res.json()) as PauseResponse;
}
