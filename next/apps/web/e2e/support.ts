// What every journey shares: a pinned day, ways to move a block that work by mouse, touch and keyboard, a
// watcher that records every request, invented Google answers, and the checks on what is stored.
// Everything here is made up: Meera, Ravi, the amounts, the mails.
import { existsSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import AxeBuilder from "@axe-core/playwright";
import { type BrowserContext, expect, type Page, type Request, type Route, type TestInfo } from "@playwright/test";

/** The day every journey pretends it is. The sample, the weeks and the mails are all dated from it. */
export const TODAY = "2026-12-17";
export const START = `/?today=${TODAY}`;
/**
 * Invite codes the local server accepts. The server lets one invite make only a few keeps a day (`vault/limits`),
 * and the journeys make more than that, so each opening with an invite takes the next code in turn. Run the server
 * with the same list: `--var INVITE_CODES:test,j1,j2,…` and `E2E_INVITES=test,j1,j2,…`.
 */
export const INVITES = (process.env.E2E_INVITES ?? "test").split(",").filter(Boolean);
let turn = 0;
let last = INVITES[0] as string;
const nextInvite = (): string => {
  last = INVITES[turn++ % INVITES.length] as string;
  return last;
};
/** The invite the last opening with one used: what the page should send. */
export const lastInvite = (): string => last;

/** Where `wrangler dev` keeps its Durable Objects, so a journey can look at what the server really holds. */
export const STATE = process.env.E2E_STATE ?? "/tmp/claude-1000/s/018877319804/scratchpad/state-8802";

export const isPhone = (info: TestInfo) => info.project.name === "phone";

// ---- opening ---------------------------------------------------------------------------------------------

export interface Open {
  /** `#code=test`: lets this device ask Claude and make a keep. */
  invite?: boolean;
  theme?: "light" | "dark";
  /** What the server says it offers. Defaults to what the local server really says. */
  config?: { google?: string | null; claude?: boolean };
  /** Extra address after the query, such as `#keep=…`. */
  hash?: string;
}

/** Open the app. With `config`, the page is told the server offers Google or Claude (it does not, locally). */
export async function open(page: Page, o: Open = {}): Promise<void> {
  if (o.config) {
    const body = { google: o.config.google ?? null, claude: o.config.claude ?? false };
    await page.route("**/api/config", (r) => r.fulfill({ json: body }));
  }
  const theme = o.theme ? `&theme=${o.theme}` : "";
  const hash = o.hash ?? (o.invite ? `#code=${nextInvite()}` : "");
  await page.goto(`${START}${theme}${hash}`);
}

/** The sample is up: Meera's weeks with Goa waiting in the tray. */
export async function sampleReady(page: Page): Promise<void> {
  await expect(page.getByRole("heading", { name: "Meera’s weeks" })).toBeVisible();
  await expect(page.locator("[data-tray=goa]")).toBeVisible();
}

// ---- moving a block ----------------------------------------------------------------------------------------

export const sheet = (page: Page) => page.locator(".ws-sheet");
export const headline = (page: Page) => sheet(page).locator(".j-sheet__title").first();

/** By tap or click: pick the block up, then the weekend. */
export async function tapOn(page: Page, id: string, sat: string, how: "tap" | "click" = "click"): Promise<void> {
  const block = page.locator(`[data-tray="${id}"]`);
  const drop = page.locator(`[data-drop="${sat}"]`);
  if (how === "tap") {
    await block.tap();
    await drop.scrollIntoViewIfNeeded();
    await drop.tap();
  } else {
    await block.click();
    await drop.scrollIntoViewIfNeeded();
    await drop.click();
  }
}

/** The weekend row's middle, on screen, after scrolling it into view. */
async function rowBox(page: Page, sat: string) {
  const row = page.locator(`[data-sat="${sat}"]`);
  await row.scrollIntoViewIfNeeded();
  const box = await row.boundingBox();
  if (!box) throw new Error(`no row for ${sat}`);
  return box;
}

/** By mouse: press the block in the tray, carry it, let go over a weekend. */
export async function dragOn(page: Page, id: string, sat: string): Promise<void> {
  const from = await page.locator(`[data-tray="${id}"]`).boundingBox();
  if (!from) throw new Error("no block to carry");
  const row = await rowBox(page, sat);
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
  await page.mouse.down();
  await page.mouse.move(from.x + from.width / 2, from.y - 60, { steps: 4 });
  await page.mouse.move(row.x + row.width - 40, row.y + row.height / 2, { steps: 10 });
  await page.waitForTimeout(150);
  await page.mouse.up();
}

/**
 * By finger: a real touch drag. A touch carries the block above the finger so the finger never hides the
 * week, so the finger goes that far below the weekend.
 */
export async function touchDragOn(page: Page, id: string, sat: string): Promise<void> {
  const cdp = await page.context().newCDPSession(page);
  const from = await page.locator(`[data-tray="${id}"]`).boundingBox();
  if (!from) throw new Error("no block to carry");
  const row = await rowBox(page, sat);
  const sx = from.x + from.width / 2;
  const sy = from.y + from.height / 2;
  const ex = row.x + row.width - 40;
  const ey = row.y + row.height / 2 + from.height / 2 + 34;
  await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: sx, y: sy }] });
  for (let k = 1; k <= 14; k++) {
    const t = k / 14;
    await cdp.send("Input.dispatchTouchEvent", {
      type: "touchMove",
      touchPoints: [{ x: sx + (ex - sx) * t, y: sy + (ey - sy) * t }],
    });
    await page.waitForTimeout(25);
  }
  await page.waitForTimeout(150);
  await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await cdp.detach();
}

/** By keyboard: Enter on the block, arrows to a weekend `down` rows below the first, Enter again. */
export async function keysOn(page: Page, id: string, down: number): Promise<void> {
  await page.locator(`[data-tray="${id}"]`).focus();
  await page.keyboard.press("Enter");
  await expect(page.locator("[data-drop]").first()).toBeFocused();
  for (let i = 0; i < down; i++) await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
}

export const yes = (page: Page) => sheet(page).getByRole("button", { name: /^Yes/ });
export const no = (page: Page) => sheet(page).getByRole("button", { name: "No", exact: true });

/** The pieces on the weeks, by what a screen reader would hear. */
export const pieces = (page: Page): Promise<string[]> =>
  page.locator("[data-piece]").evaluateAll((els) => els.map((e) => e.getAttribute("aria-label") ?? "").sort());

// ---- starting your own weeks ----------------------------------------------------------------------------------

/** From the sample to the person's own empty weeks, by trying one yes first, then "Start mine" (always in sight). */
export async function startOwn(page: Page): Promise<void> {
  await sampleReady(page);
  await tapOn(page, "goa", "2027-01-16");
  await page.getByRole("button", { name: "Start mine" }).click();
  await expect(page.getByRole("heading", { name: "What do you want?" })).toBeVisible();
}

export const sayBox = (page: Page) => page.locator(".say-input");

/** Type into the box and press Enter. */
export async function say(page: Page, text: string): Promise<void> {
  await sayBox(page).fill(text);
  await sayBox(page).press("Enter");
}

/** Past "What do you want?" and "What else is coming?" to the resting weeks. */
export async function finishStarting(page: Page): Promise<void> {
  await page.getByRole("button", { name: "That’s all for now" }).click();
  await expect(page.getByRole("button", { name: "Bring in more" })).toBeVisible();
}

// ---- what the page stored and what the server holds -----------------------------------------------------------

export interface StoredItem {
  id: string;
  of: string | null;
  title: string;
  when: unknown;
  hours?: number | null;
  yes: boolean;
  amount?: number | [number, number];
  have?: boolean;
  basis?: { kind: string; note: string; on: string };
}
export interface StoredRecord {
  mode: "sample" | "own";
  items: StoredItem[];
  sent: { on: string; segments: { text: string; hidden: boolean }[]; wants: string[]; ids: string[] }[];
  brought: { on: string; from: string; looked: number; used: number }[];
  invite?: string;
  kept?: boolean;
  step: string | null;
}

/** The one record this browser keeps, without creating a database that is not there. */
export function stored(page: Page): Promise<StoredRecord | null> {
  return page.evaluate(
    () =>
      new Promise<StoredRecord | null>((resolve) => {
        indexedDB.databases().then((dbs) => {
          if (!dbs.some((d) => d.name === "jarvis")) return resolve(null);
          const open = indexedDB.open("jarvis");
          open.onsuccess = () => {
            const db = open.result;
            if (!db.objectStoreNames.contains("kv")) return resolve(null);
            const got = db.transaction("kv").objectStore("kv").get("saved");
            got.onsuccess = () => {
              db.close();
              resolve((got.result as StoredRecord | undefined) ?? null);
            };
          };
          open.onerror = () => resolve(null);
        });
      }),
  );
}

/**
 * The record once it says what the journey expects. The app saves a moment after a change, so a look straight
 * after is a look at the step before; this waits for the save, up to a few seconds, and returns what is there.
 */
export async function savedWhen(
  page: Page,
  ok: (r: StoredRecord) => boolean = () => true,
): Promise<StoredRecord | null> {
  let last: StoredRecord | null = null;
  for (let i = 0; i < 40; i++) {
    last = await stored(page);
    if (last && ok(last)) return last;
    await page.waitForTimeout(150);
  }
  return last;
}

/** Everything this site keeps in the browser, as one string, so a journey can look for something in it. */
export function everythingStored(page: Page): Promise<string> {
  return page.evaluate(async () => {
    const out: string[] = [];
    out.push(JSON.stringify({ ...localStorage }), JSON.stringify({ ...sessionStorage }));
    for (const k of await caches.keys()) out.push(`cache:${k}`);
    for (const d of await indexedDB.databases()) {
      if (!d.name) continue;
      await new Promise<void>((resolve) => {
        const open = indexedDB.open(d.name as string);
        open.onsuccess = () => {
          const db = open.result;
          const names = [...db.objectStoreNames];
          if (!names.length) {
            db.close();
            return resolve();
          }
          const tx = db.transaction(names);
          let left = names.length;
          for (const n of names) {
            const all = tx.objectStore(n).getAll();
            const keys = tx.objectStore(n).getAllKeys();
            all.onsuccess = () => {
              keys.onsuccess = () => {
                out.push(JSON.stringify({ n, keys: keys.result, values: all.result }));
                if (--left === 0) {
                  db.close();
                  resolve();
                }
              };
            };
          }
        };
        open.onerror = () => resolve();
      });
    }
    return out.join("\n");
  });
}

/** Whether this site has any database in the browser at all. */
export const databases = (page: Page): Promise<string[]> =>
  page.evaluate(async () => (await indexedDB.databases()).map((d) => d.name ?? ""));

export interface ServerHolds {
  /** Locked records the server holds, over every keep. */
  records: number;
  /** Every stored value that could be text, joined, so a journey can look for words in it. */
  text: string;
}

/** What the local server's tables hold right now: the records and everything else, as text. */
export function serverHolds(): ServerHolds {
  const dir = join(STATE, "v3", "do", "jarvis-next-Vault");
  const out: ServerHolds = { records: 0, text: "" };
  if (!existsSync(dir)) return out;
  for (const f of readdirSync(dir).filter((n) => n.endsWith(".sqlite") && n !== "metadata.sqlite")) {
    let db: DatabaseSync | null = null;
    try {
      db = new DatabaseSync(join(dir, f), { readOnly: true });
      const tables = db.prepare("select name from sqlite_master where type = 'table'").all() as { name: string }[];
      for (const { name } of tables) {
        if (name.startsWith("_")) continue;
        const st = db.prepare(`select * from "${name}"`);
        st.setReadBigInts(true);
        const rows = st.all();
        if (name === "records") out.records += rows.length;
        out.text += `${JSON.stringify(rows, (_k, v) => (typeof v === "bigint" ? v.toString() : v))}\n`;
      }
    } catch {
      // A file being rewritten right now: the next look will see it.
    } finally {
      db?.close();
    }
  }
  return out;
}

// ---- watching the network --------------------------------------------------------------------------------------

export interface Seen {
  url: URL;
  method: string;
  body: string;
  headers: Record<string, string>;
}

/**
 * Records every request the page makes, by host. Anything that is neither our own server nor one of Google's
 * mocked answers is a failure of the journey: nothing may leave for anywhere else.
 */
export function watch(page: Page) {
  const all: Seen[] = [];
  const onRequest = (r: Request) => {
    const url = new URL(r.url());
    if (url.protocol === "data:" || url.protocol === "blob:") return;
    all.push({ url, method: r.method(), body: r.postData() ?? "", headers: r.headers() });
  };
  page.on("request", onRequest);
  const origin = () => new URL(page.url()).origin;
  return {
    all,
    ours: () => all.filter((s) => s.url.origin === origin()),
    api: () => all.filter((s) => s.url.origin === origin() && s.url.pathname.startsWith("/api/")),
    elsewhere: () => all.filter((s) => s.url.origin !== origin()),
    hosts: () => [...new Set(all.map((s) => s.url.host))],
    stop: () => page.off("request", onRequest),
    clear: () => {
      all.length = 0;
    },
  };
}

/** Anything that went to our server and mentions one of `words` in its address, headers or body. */
export function leaked(seen: Seen[], words: string[]): string[] {
  const hits: string[] = [];
  for (const s of seen) {
    const hay = `${s.url.pathname}${s.url.search}${s.body}${JSON.stringify(s.headers)}`.toLowerCase();
    for (const w of words) if (hay.includes(w.toLowerCase())) hits.push(`${s.method} ${s.url.pathname}: ${w}`);
  }
  return hits;
}

// ---- Google, as invented ----------------------------------------------------------------------------------------

export interface GoogleMock {
  /** Messages in Gmail's own shape. */
  mails?: GmailMessage[];
  /** Calendar events in Google's own shape. */
  events?: unknown[];
  /** What the mail answers with instead, when Google should fail. */
  mailStatus?: number;
  /** Return from the consent screen as a refusal. */
  refuse?: boolean;
  token?: string;
}
export interface GmailMessage {
  id: string;
  internalDate: string;
  payload: {
    mimeType: string;
    headers: { name: string; value: string }[];
    body: { data: string };
  };
}

/** The day a mail is dated, at noon in India, as Gmail writes it. */
const dayMs = (day: string) => String(Date.parse(`${day}T12:00:00+05:30`));
const b64 = (s: string) => Buffer.from(s, "utf8").toString("base64url");

/** One plain-text mail in Gmail's shape. */
export function mail(id: string, from: string, subject: string, day: string, text: string): GmailMessage {
  return {
    id,
    internalDate: dayMs(day),
    payload: {
      mimeType: "text/plain",
      headers: [
        { name: "From", value: from },
        { name: "Subject", value: subject },
        { name: "Date", value: new Date(Number(dayMs(day))).toUTCString() },
      ],
      body: { data: b64(text) },
    },
  };
}

/**
 * Stands in for Google: the consent screen sends the person straight back with a key, and the Gmail and
 * Calendar addresses answer from `g`. Nothing reaches the real Google. Returns what was asked of each.
 */
export async function mockGoogle(ctx: BrowserContext | Page, g: GoogleMock = {}) {
  const asked = { consent: [] as string[], mail: [] as string[], calendar: [] as string[] };
  const token = g.token ?? "ya29.invented-token-for-journeys";
  await ctx.route("https://accounts.google.com/**", (route: Route) => {
    const u = new URL(route.request().url());
    asked.consent.push(u.search);
    const back = new URL(u.searchParams.get("redirect_uri") as string);
    const state = u.searchParams.get("state") ?? "";
    const frag = g.refuse
      ? `#error=access_denied&state=${state}`
      : `#state=${state}&access_token=${token}&token_type=Bearer&expires_in=3599&scope=${encodeURIComponent(
          u.searchParams.get("scope") ?? "",
        )}`;
    // Back to the same page, with the day still pinned, as a real return would land on the same address.
    return route.fulfill({
      status: 302,
      headers: { location: `${back.origin}${back.pathname}?today=${TODAY}${frag}` },
    });
  });
  await ctx.route("https://gmail.googleapis.com/**", (route: Route) => {
    const u = new URL(route.request().url());
    asked.mail.push(`${u.pathname}${u.search}`);
    if (g.mailStatus) return route.fulfill({ status: g.mailStatus, body: "{}" });
    const mails = g.mails ?? [];
    const one = /\/messages\/([^/?]+)$/.exec(u.pathname);
    if (one) {
      const m = mails.find((x) => x.id === decodeURIComponent(one[1] as string));
      return m ? route.fulfill({ json: m }) : route.fulfill({ status: 404, body: "{}" });
    }
    return route.fulfill({ json: { messages: mails.map((m) => ({ id: m.id })) } });
  });
  await ctx.route("https://www.googleapis.com/**", (route: Route) => {
    const u = new URL(route.request().url());
    asked.calendar.push(`${u.pathname}${u.search}`);
    return route.fulfill({ json: { items: g.events ?? [] } });
  });
  return asked;
}

// ---- accessibility ----------------------------------------------------------------------------------------------

/** Violations axe finds on what is on screen now, as short lines. */
export async function violations(page: Page): Promise<string[]> {
  // The weeks are the page's <main>, the top its header and the sheet an aside, so every landmark rule runs.
  const r = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"])
    .analyze();
  return r.violations.map(
    (v) =>
      `${v.id} (${v.impact}): ${v.help} — ${v.nodes
        .slice(0, 3)
        .map((n) => n.target.join(" "))
        .join(" | ")}`,
  );
}

/** Wait for animation to settle, so contrast is measured on what people see and not mid-fade. */
export async function settle(page: Page, ms = 1300): Promise<void> {
  await page.waitForTimeout(ms);
}
