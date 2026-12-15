export interface Config { workerUrl: string; token: string; userId: string; deviceId: string }
export interface Status { at: number; ready: number; coverable: number; grantedJobs: string[]; error?: string }

export async function getConfig(): Promise<Config | null> {
  const { config } = await chrome.storage.local.get("config");
  const c = config as Partial<Config> | undefined;
  if (!c?.workerUrl || !c.token || !c.userId || !c.deviceId) return null;
  return c as Config;
}
// Chrome match patterns ignore the port, so the grant covers scheme + host only.
export const originPattern = (workerUrl: string) => { const u = new URL(workerUrl); return `${u.protocol}//${u.hostname}/*`; };
export const apiBase = (c: Config) => `${new URL(c.workerUrl).origin}/v1/spike/u/${encodeURIComponent(c.userId)}`;

/** category -> `w1.` string. Never holds a plaintext key. */
export async function getWrapped(): Promise<Record<string, string>> {
  const { wrapped } = await chrome.storage.local.get("wrapped");
  return (wrapped as Record<string, string> | undefined) ?? {};
}
export async function putWrapped(category: string, w: string): Promise<void> {
  const cur = await getWrapped();
  cur[category] = w;
  await chrome.storage.local.set({ wrapped: cur });
}
