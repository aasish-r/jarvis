// Scenario S5, extension half (AC5): a Playwright-loaded MV3 extension polls, grants only the needed categories,
// the job ends `done`, and a repeated grant is a no-op. Runs against the T2 spike Worker on `wrangler dev`.
import { chromium, expect, test, type BrowserContext, type Page, type Worker } from "@playwright/test";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { PORT, TOKEN } from "../playwright.config";

const ORIGIN = `http://127.0.0.1:${PORT}`;
const USER = "u_t7_ext";
const DEVICE = "chrome-ext-1";
const BASE = `${ORIGIN}/v1/spike/u/${USER}`;
const PERIOD_MS = 0.1 * 60_000; // test build: 0.1 min (see build.mjs)
const canaries = JSON.parse(readFileSync(resolve("../contracts/canaries.json"), "utf8"));
const sample = canaries.sample_task as { id: string; title: string; notes: string; amountPaise: number };
const canaryStrings: string[] = [...Object.values<string[]>(canaries.never_send), ...Object.values<string[]>(canaries.pseudonymise)].flat();

const b64u = (b: Uint8Array) => Buffer.from(b).toString("base64url");
const TASKS_DEK = b64u(crypto.getRandomValues(new Uint8Array(32)));
const FINANCE_DEK = b64u(crypto.getRandomValues(new Uint8Array(32)));

async function api<T = any>(method: "GET" | "POST", path: string, body?: unknown): Promise<{ status: number; body: T }> {
  const r = await fetch(BASE + path, {
    method,
    headers: { authorization: `Bearer ${TOKEN}`, "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return { status: r.status, body: (await r.json()) as T };
}
const jobs = async () => (await api<any[]>("GET", "/jobs")).body;
const dump = async () => JSON.stringify((await api("GET", "/debug/dump")).body);

async function waitFor<T>(fn: () => Promise<T | undefined | false>, ms: number, what: string): Promise<T> {
  const end = Date.now() + ms;
  for (;;) {
    const v = await fn();
    if (v) return v;
    if (Date.now() > end) throw new Error(`timed out waiting for ${what}`);
    await new Promise((r) => setTimeout(r, 250));
  }
}

test.describe.serial("S5 extension helper", () => {
  let ctx: BrowserContext;
  let sw: Worker;
  let extId: string;
  let taskJob: string;
  let financeJob: string;
  const grantBodies: string[] = [];
  const requestHosts = new Set<string>();

  test.beforeAll(async () => {
    const ext = resolve("dist-test");
    ctx = await chromium.launchPersistentContext(mkdtempSync(join(tmpdir(), "t7-")), {
      channel: "chromium", // new headless mode, which supports extensions
      headless: true,
      args: [`--disable-extensions-except=${ext}`, `--load-extension=${ext}`],
    });
    ctx.on("request", (r) => {
      const u = new URL(r.url());
      if (u.protocol.startsWith("http")) requestHosts.add(u.host);
      if (r.method() === "POST" && u.pathname.endsWith("/jobs/grant")) grantBodies.push(r.postData() ?? "");
    });
    sw = ctx.serviceWorkers()[0] ?? (await ctx.waitForEvent("serviceworker"));
    extId = new URL(sw.url()).host;

    // Seed: a task with the canary content, a due `tasks` job and a due `finance` job.
    expect((await api("POST", "/tasks", { id: sample.id, title: sample.title, notes: sample.notes, amountPaise: sample.amountPaise, status: "open", dueAt: 0, grant: { keys: { tasks: TASKS_DEK } } })).status).toBe(200);
    const due = Date.now() + 1500;
    taskJob = (await api("POST", "/jobs", { kind: "nightly-summary", categories: ["tasks"], dueAt: due, notAfter: 0, coalesceKey: "nightly-summary:t7" })).body.id;
    financeJob = (await api("POST", "/jobs", { kind: "finance-digest", categories: ["finance"], dueAt: due, notAfter: 0, coalesceKey: "finance-digest:t7" })).body.id;
  });
  test.afterAll(async () => ctx?.close());

  test("no helper online: due jobs become ready and stay ready", async () => {
    await waitFor(async () => (await jobs()).every((j) => j.status === "ready"), 15_000, "both jobs ready");
    await new Promise((r) => setTimeout(r, PERIOD_MS * 2 + 1000)); // two alarm periods with an unconfigured extension
    const all = await jobs();
    expect(all.find((j) => j.id === taskJob).status).toBe("ready");
    expect(all.find((j) => j.id === financeJob).status).toBe("ready");
  });

  test("configure + provision a tasks DEK; the extension holds no finance key", async () => {
    const page: Page = await ctx.newPage();
    await page.goto(`chrome-extension://${extId}/options.html`);
    await page.fill("#workerUrl", ORIGIN);
    await page.fill("#token", TOKEN);
    await page.fill("#userId", USER);
    await page.fill("#deviceId", DEVICE);
    await page.click("#save");
    await expect(page.locator("#msg")).toContainText("device registered", { timeout: 15_000 });

    await page.goto(`chrome-extension://${extId}/provision.html`);
    await page.selectOption("#category", "tasks");
    await page.fill("#dek", TASKS_DEK);
    await page.click("#import");
    await expect(page.locator("#msg")).toContainText("Stored a wrapped tasks key");
    await expect(page.locator("#dek")).toHaveValue("");
    await page.close();

    const state = await sw.evaluate(async () => {
      const all = await chrome.storage.local.get(null);
      return { wrapped: all.wrapped as Record<string, string>, raw: JSON.stringify(all) };
    });
    expect(Object.keys(state.wrapped)).toEqual(["tasks"]); // no finance key, ever
    expect(state.wrapped.tasks).toMatch(/^w1\.kek:ext:1\.[\w-]{16}\.[\w-]+$/);
    expect(state.raw).not.toContain(TASKS_DEK); // only the wrapped form is persisted
    expect(state.raw).not.toContain(FINANCE_DEK);
  });

  test("KEK is a non-extractable AES-256-GCM CryptoKey in IndexedDB", async () => {
    const page = await ctx.newPage();
    await page.goto(`chrome-extension://${extId}/options.html`);
    const info = await page.evaluate(
      () =>
        new Promise<{ extractable: boolean; alg: string; length: number }>((resolve, reject) => {
          const r = indexedDB.open("jarvis-helper", 1);
          r.onsuccess = () => {
            const q = r.result.transaction("keys").objectStore("keys").get("kek:ext:1");
            q.onsuccess = () => resolve({ extractable: q.result.extractable, alg: q.result.algorithm.name, length: q.result.algorithm.length });
            q.onerror = () => reject(q.error);
          };
        }),
    );
    expect(info).toEqual({ extractable: false, alg: "AES-GCM", length: 256 });
    await page.close();
  });

  test("the tasks job ends done within 2 alarm periods; the finance job stays ready", async () => {
    const t0 = Date.now(); // provisioning finished just before this
    await waitFor(async () => (await jobs()).find((j) => j.id === taskJob)?.status === "done", PERIOD_MS * 2 + 4000, "tasks job done");
    const elapsed = Date.now() - t0;
    console.log(`tasks job done ${elapsed} ms after provisioning (period ${PERIOD_MS} ms)`);
    expect(elapsed).toBeLessThanOrEqual(PERIOD_MS * 2 + 4000);

    const all = await jobs();
    const t = all.find((j) => j.id === taskJob);
    expect(t.status).toBe("done");
    expect(t.attempts).toBe(1);
    expect(all.find((j) => j.id === financeJob).status).toBe("ready");

    // Exactly one grant was sent, naming only `tasks`; the summary decrypts with the tasks key.
    expect(grantBodies).toHaveLength(1);
    const g = JSON.parse(grantBodies[0]!);
    expect(Object.keys(g.keys)).toEqual(["tasks"]);
    expect(g.deviceId).toBe(DEVICE);
    expect(g.grantId).toMatch(/^[0-9a-f-]{36}$/);
    const s = await api<any[]>("POST", "/summaries/list", { grant: { keys: { tasks: TASKS_DEK } } });
    expect(JSON.stringify(s.body)).toContain("Focus on the repayment first.");
  });

  test("later alarms are no-ops, and a replayed grant changes nothing", async () => {
    const before = await dump();
    const jobsBefore = JSON.stringify(await jobs());
    await new Promise((r) => setTimeout(r, PERIOD_MS * 2 + 500)); // the extension polls again: finance not coverable
    expect(grantBodies).toHaveLength(1); // it did not grant again
    const status = await sw.evaluate(async () => (await chrome.storage.local.get("status")).status);
    expect(status).toMatchObject({ ready: 1, coverable: 0, grantedJobs: [] });

    const replay = await api<any[]>("POST", "/jobs/grant", JSON.parse(grantBodies[0]!)); // same grantId
    expect(replay.status).toBe(200);
    expect(replay.body).toEqual([{ id: taskJob, status: "done", resultCode: "ok" }]);
    expect(await dump()).toBe(before); // the replay changed nothing, byte for byte
    expect(JSON.stringify(await jobs())).toBe(jobsBefore);

    // A new grant with nothing ready for it returns [] and touches no job, task or summary. (The Worker does
    // record an empty `grants` row for it: api.md says "changes nothing"; see FINDINGS.)
    const fresh = await api<any[]>("POST", "/jobs/grant", { grantId: crypto.randomUUID(), deviceId: DEVICE, keys: { tasks: TASKS_DEK } });
    expect(fresh.body).toEqual([]);
    const after = JSON.parse(await dump());
    const prior = JSON.parse(before);
    for (const t of ["tasks", "jobs", "summaries", "devices"]) expect(after[t]).toEqual(prior[t]);
  });

  test("least privilege: only the Worker origin is contacted; raw dump has no canaries", async () => {
    expect([...requestHosts]).toEqual([`127.0.0.1:${PORT}`]);
    const granted = await sw.evaluate(() => chrome.permissions.getAll());
    expect(granted.origins).toEqual(["http://127.0.0.1/*"]) // match patterns carry no port;
    for (const dir of ["dist", "dist-test"]) {
      const manifest = JSON.parse(readFileSync(`${dir}/manifest.json`, "utf8"));
      expect(JSON.stringify(manifest)).not.toContain("<all_urls>");
      expect(manifest.content_scripts).toBeUndefined();
      expect(manifest.permissions).toEqual(["alarms", "storage"]);
      // Production: no static host permission at all (optional only). Test build: just the loopback test origin.
      expect(manifest.host_permissions).toEqual(dir === "dist" ? undefined : ["http://127.0.0.1/*"]);
    }

    const d = await dump();
    for (const c of canaries.sample_task ? [...canaryStrings, sample.title, sample.notes, String(sample.amountPaise), TASKS_DEK, FINANCE_DEK] : canaryStrings) {
      expect(d, `canary ${c.slice(0, 12)}`).not.toContain(c);
    }
  });
});
