// MV3 service worker. A 1-minute alarm polls GET /jobs/ready; for ready jobs whose categories it holds keys for,
// it unwraps only those DEKs, POSTs one grant with a fresh grantId and drops the key strings. Never logs keys.
import { apiBase, getConfig, getWrapped, originPattern, type Status } from "./config";
import { getKek, unwrapDekB64u } from "./keys";

declare const __ALARM_MINUTES__: number;
const ALARM = "jarvis-poll";

interface ReadyJob { id: string; kind: string; categories: string[]; dueAt: number }

async function ensureAlarm() {
  if (!(await chrome.alarms.get(ALARM))) chrome.alarms.create(ALARM, { periodInMinutes: __ALARM_MINUTES__ });
}
chrome.runtime.onInstalled.addListener(ensureAlarm);
chrome.runtime.onStartup.addListener(ensureAlarm);
void ensureAlarm();

chrome.alarms.onAlarm.addListener((a) => {
  if (a.name === ALARM) void navigator.locks.request(ALARM, () => poll()); // one poll at a time
});

async function setStatus(s: Status) {
  await chrome.storage.local.set({ status: s });
}

async function poll(): Promise<void> {
  const cfg = await getConfig();
  if (!cfg) return;
  const at = Date.now();
  try {
    // Without the runtime-granted host permission for the Worker's origin there is nothing to do.
    if (!(await chrome.permissions.contains({ origins: [originPattern(cfg.workerUrl)] }))) {
      return await setStatus({ at, ready: 0, coverable: 0, grantedJobs: [], error: "no-host-permission" });
    }
    const headers = { authorization: `Bearer ${cfg.token}` };
    const r = await fetch(`${apiBase(cfg)}/jobs/ready`, { headers });
    if (!r.ok) return await setStatus({ at, ready: 0, coverable: 0, grantedJobs: [], error: `ready-${r.status}` });
    const jobs = (await r.json()) as ReadyJob[];

    const held = new Set(Object.keys(await getWrapped()));
    const coverable = jobs.filter((j) => j.categories.every((c) => held.has(c)));
    if (coverable.length === 0) return await setStatus({ at, ready: jobs.length, coverable: 0, grantedJobs: [] });

    // Least privilege: only the categories the coverable jobs need (a `finance` job is never covered).
    const need = [...new Set(coverable.flatMap((j) => j.categories))];
    const kek = await getKek(false);
    if (!kek) return await setStatus({ at, ready: jobs.length, coverable: coverable.length, grantedJobs: [], error: "no-kek" });
    const wrapped = await getWrapped();
    let body: string | null;
    {
      const keys: Record<string, string> = {};
      for (const c of need) keys[c] = await unwrapDekB64u(kek, cfg.userId, c, wrapped[c]!);
      body = JSON.stringify({ grantId: crypto.randomUUID(), deviceId: cfg.deviceId, keys });
      for (const c of need) delete keys[c]; // drop the key strings; JS cannot zero them, GC reclaims
    }
    const g = await fetch(`${apiBase(cfg)}/jobs/grant`, { method: "POST", headers: { ...headers, "content-type": "application/json" }, body });
    body = null;
    if (!g.ok) return await setStatus({ at, ready: jobs.length, coverable: coverable.length, grantedJobs: [], error: `grant-${g.status}` });
    const results = (await g.json()) as { id: string; status: string }[];
    await setStatus({ at, ready: jobs.length, coverable: coverable.length, grantedJobs: results.map((x) => `${x.id}:${x.status}`) });
  } catch (e) {
    await setStatus({ at, ready: 0, coverable: 0, grantedJobs: [], error: (e as Error).name }); // name only, never a message
  }
}
