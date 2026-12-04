// Typed wrappers around chrome.storage.local for the wellbeing extension.
//
// Keys are namespaced under JARVIS_PREFIX to avoid colliding with anything else
// living in chrome.storage.local. All values are JSON-serializable primitives.

import type { PauseContext } from "./api";

const PREFIX = "jarvis_wellbeing.";

const KEYS = {
  jarvisUrl: `${PREFIX}jarvis_url`,
  deviceId: `${PREFIX}device_id`,
  deviceToken: `${PREFIX}device_token`,
  allowlist: `${PREFIX}allowlist`,
  flushIntervalSeconds: `${PREFIX}flush_interval_seconds`,
  captureTitles: `${PREFIX}capture_titles`,
  captureIncognito: `${PREFIX}capture_incognito`,
  lastFlushAt: `${PREFIX}last_flush_at`,
  queuedCount: `${PREFIX}queued_count`,
} as const;

// The pause cache and the "open for N minutes" grace. Kept outside KEYS so
// the pairing/config accessors are untouched; clearConnection removes both.
const PAUSE_KEYS = {
  context: `${PREFIX}pause_context`,
  contextAt: `${PREFIX}pause_context_at`,
  openUntil: `${PREFIX}pause_open_until`,
} as const;

export type StoredConfig = {
  jarvisUrl: string | null;
  deviceId: string | null;
  deviceToken: string | null;
  allowlist: string[];
  flushIntervalSeconds: number;
  captureTitles: boolean;
  captureIncognito: boolean;
  lastFlushAt: string | null;
  queuedCount: number;
};

export const DEFAULT_JARVIS_URL = "http://localhost:8000";
export const DEFAULT_FLUSH_INTERVAL_SECONDS = 900; // 15 minutes

async function get<T>(key: string, fallback: T): Promise<T> {
  const result = await chrome.storage.local.get(key);
  if (result[key] === undefined || result[key] === null) {
    return fallback;
  }
  return result[key] as T;
}

async function set(key: string, value: unknown): Promise<void> {
  await chrome.storage.local.set({ [key]: value });
}

export async function getStoredConfig(): Promise<StoredConfig> {
  const result = await chrome.storage.local.get(Object.values(KEYS));
  return {
    jarvisUrl: (result[KEYS.jarvisUrl] as string | undefined) ?? null,
    deviceId: (result[KEYS.deviceId] as string | undefined) ?? null,
    deviceToken: (result[KEYS.deviceToken] as string | undefined) ?? null,
    allowlist: (result[KEYS.allowlist] as string[] | undefined) ?? [],
    flushIntervalSeconds:
      (result[KEYS.flushIntervalSeconds] as number | undefined) ??
      DEFAULT_FLUSH_INTERVAL_SECONDS,
    captureTitles: (result[KEYS.captureTitles] as boolean | undefined) ?? true,
    captureIncognito:
      (result[KEYS.captureIncognito] as boolean | undefined) ?? false,
    lastFlushAt: (result[KEYS.lastFlushAt] as string | undefined) ?? null,
    queuedCount: (result[KEYS.queuedCount] as number | undefined) ?? 0,
  };
}

export async function setConnection(
  jarvisUrl: string,
  deviceId: string,
  deviceToken: string,
): Promise<void> {
  await chrome.storage.local.set({
    [KEYS.jarvisUrl]: jarvisUrl,
    [KEYS.deviceId]: deviceId,
    [KEYS.deviceToken]: deviceToken,
  });
}

export async function clearConnection(): Promise<void> {
  await chrome.storage.local.remove([
    ...Object.values(KEYS),
    ...Object.values(PAUSE_KEYS),
  ]);
}

export async function setRemoteConfig(cfg: {
  allowlist: string[];
  flushIntervalSeconds: number;
  captureTitles: boolean;
  captureIncognito: boolean;
}): Promise<void> {
  await chrome.storage.local.set({
    [KEYS.allowlist]: cfg.allowlist,
    [KEYS.flushIntervalSeconds]: cfg.flushIntervalSeconds,
    [KEYS.captureTitles]: cfg.captureTitles,
    [KEYS.captureIncognito]: cfg.captureIncognito,
  });
}

export async function setLastFlushAt(iso: string): Promise<void> {
  await set(KEYS.lastFlushAt, iso);
}

export async function setQueuedCount(n: number): Promise<void> {
  await set(KEYS.queuedCount, n);
}

export async function getJarvisUrl(): Promise<string | null> {
  return get<string | null>(KEYS.jarvisUrl, null);
}

export async function getDeviceToken(): Promise<string | null> {
  return get<string | null>(KEYS.deviceToken, null);
}

export async function getAllowlist(): Promise<string[]> {
  return get<string[]>(KEYS.allowlist, []);
}

export async function getCaptureTitles(): Promise<boolean> {
  return get<boolean>(KEYS.captureTitles, true);
}

export async function getFlushIntervalSeconds(): Promise<number> {
  return get<number>(KEYS.flushIntervalSeconds, DEFAULT_FLUSH_INTERVAL_SECONDS);
}

export type CachedPauseContext = {
  context: PauseContext;
  /** Epoch ms the context was fetched. */
  fetchedAt: number;
};

export async function getPauseCache(): Promise<CachedPauseContext | null> {
  const r = await chrome.storage.local.get([
    PAUSE_KEYS.context,
    PAUSE_KEYS.contextAt,
  ]);
  const context = r[PAUSE_KEYS.context] as PauseContext | undefined;
  const fetchedAt = r[PAUSE_KEYS.contextAt] as number | undefined;
  if (!context || typeof fetchedAt !== "number") return null;
  return { context, fetchedAt };
}

export async function setPauseCache(
  context: PauseContext,
  fetchedAt: number,
): Promise<void> {
  await chrome.storage.local.set({
    [PAUSE_KEYS.context]: context,
    [PAUSE_KEYS.contextAt]: fetchedAt,
  });
}

/** domain -> epoch ms until which that site opens without pausing. */
export async function getOpenUntil(): Promise<Record<string, number>> {
  return get<Record<string, number>>(PAUSE_KEYS.openUntil, {});
}

export async function setOpenUntil(
  domain: string,
  untilMs: number,
  nowMs: number,
): Promise<void> {
  const map = await getOpenUntil();
  const next: Record<string, number> = {};
  for (const [d, t] of Object.entries(map)) if (t > nowMs) next[d] = t;
  next[domain] = untilMs;
  await set(PAUSE_KEYS.openUntil, next);
}

export const STORAGE_KEYS = KEYS;
