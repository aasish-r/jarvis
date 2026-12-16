// Generates the synthetic "one year" sync payload as ciphertext (T13 spike, #623).
// ~5,000 transactions, ~1,000 focus sessions, ~2,000 tasks, canaries from contracts/canaries.json
// sprinkled into merchants, titles and notes. All content is fake.
//
// Writes:
//   app/public/seed/year.json     the seed blob the app downloads (ciphertext + plaintext metadata)
//   app/public/seed/dev-amk.json  spike-only AMK for the web/first-run path (fake; real AMK comes from a passkey)
//   app/.seed/expected.json       ground truth for tests (numbers only)
// Usage: node app/scripts/gen-seed.ts [--today=2026-12-16] [--force]
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import canaries from "../../../contracts/canaries.json" with { type: "json" };
import {
  AMK_ID,
  b64uEncode,
  DEK_ID,
  encryptField,
  rkKeyId,
  rkWrappedKeyId,
  wrapW1,
} from "../src/fieldcrypto.ts";
import {
  CATEGORIES,
  DAY_MS,
  dayStart,
  type Seed,
  type SeedFocusSession,
  type SeedTask,
  type SeedTransaction,
  type SpendCategory,
  USER_ID,
} from "../src/schema.ts";

const here = dirname(fileURLToPath(import.meta.url));
const appDir = join(here, "..");
const args = Object.fromEntries(process.argv.slice(2).map((a) => a.replace(/^--/, "").split("=") as [string, string]));
const TODAY = args.today ?? "2026-12-16";
const outSeed = join(appDir, "public/seed/year.json");
if (existsSync(outSeed) && !("force" in args)) {
  console.log("seed: exists, skipping (pass --force to regenerate)");
  process.exit(0);
}

// ---- deterministic content ---------------------------------------------------------------------
let s = 0x7313_2026;
const rnd = () => {
  s = (s + 0x6d2b79f5) | 0;
  let t = Math.imul(s ^ (s >>> 15), 1 | s);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};
const pick = <T>(xs: readonly T[]): T => xs[Math.floor(rnd() * xs.length)]!;
const between = (a: number, b: number) => a + Math.floor(rnd() * (b - a + 1));

const N = canaries.never_send;
const P = canaries.pseudonymise;

const MERCHANTS: Record<SpendCategory, string[]> = {
  food: ["Swiggy", "Zomato", "Meghana Foods", "Truffles", "Third Wave Coffee", "Chai Point", "Rameshwaram Cafe"],
  groceries: ["BigBasket", "Zepto", "Blinkit", "Namdhari's Fresh"],
  transport: ["Uber", "Ola", "Namma Metro", "Rapido", "HP Petrol"],
  utilities: ["BESCOM", "BWSSB", "Airtel", "ACT Fibernet"],
  shopping: ["Amazon Pay", "Flipkart", "Myntra", "Decathlon"],
  entertainment: ["BookMyShow", "Netflix", "Spotify"],
  health: ["Apollo Pharmacy", "Practo", "Cult.fit"],
  transfers: [P.individual_payee[0]!, "Rohan Iyer", "Kavya"],
  rent: ["NoBroker Rent"],
};
const WEIGHTS: [SpendCategory, number][] = [
  ["food", 34],
  ["groceries", 14],
  ["transport", 18],
  ["utilities", 5],
  ["shopping", 10],
  ["entertainment", 5],
  ["health", 5],
  ["transfers", 8],
  ["rent", 1],
];
const AMOUNT: Record<SpendCategory, [number, number]> = {
  food: [90, 1400],
  groceries: [150, 3500],
  transport: [30, 900],
  utilities: [300, 4500],
  shopping: [200, 9000],
  entertainment: [150, 1500],
  health: [100, 3000],
  transfers: [200, 15000],
  rent: [32000, 32000],
};
const TX_NOTES = [
  `Charged twice on card ${N.card[0]}, refund pending`,
  `Split with ${P.third_party_names[1]}`,
  `Paid from ${N.upi[0]}`,
  `OTP ${N.otp[0]} used for this one`,
  `Reimburse via account ${N.account_number[0]} IFSC ${N.ifsc[0]}`,
  "Office lunch",
  "Weekend",
];
const FOCUS_TITLES = [
  "Deep work: design doc",
  "Write quarterly report",
  "Study: distributed systems",
  `Prep 1:1 with ${P.third_party_names[1]}`,
  `Review ${P.third_party_names[0]}'s pull request`,
  `Tax filing, PAN ${N.pan[0]}`,
  `Plan ${P.third_party_names[2]}'s birthday`,
  "Inbox zero",
  "Read: Designing Data-Intensive Applications",
];
const TASK_TITLES = [
  canaries.sample_task.title,
  "Renew car insurance for " + N.vehicle[0],
  `Call ${P.third_party_names[2]} about the weekend`,
  `Send ${P.third_party_names[1]} the slides`,
  "Book dentist appointment",
  "Pay BESCOM bill",
  "Update passport address",
  `Ask ${P.individual_payee[0]} for the invoice`,
  "Clean up photos backup",
  "Order printer ink",
];
const TASK_NOTES = [
  canaries.sample_task.notes,
  `Aadhaar ${N.aadhaar_formatted[0]} needed at the counter`,
  `Email ${N.email[0]} with the receipt`,
  `Phone ${N.phone[0]}`,
  null,
  null,
  "Low priority",
];

function weighted(): SpendCategory {
  const total = WEIGHTS.reduce((a, [, w]) => a + w, 0);
  let r = rnd() * total;
  for (const [c, w] of WEIGHTS) if ((r -= w) < 0) return c;
  return "food";
}

// ---- keys --------------------------------------------------------------------------------------
const aes = (extractable: boolean, usages: KeyUsage[]) =>
  crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, extractable, usages) as Promise<CryptoKey>;
const amk = await aes(true, ["wrapKey", "unwrapKey"]);
const deks = { finance: await aes(true, ["wrapKey", "unwrapKey"]), tasks: await aes(true, ["wrapKey", "unwrapKey"]) };

async function newRecord(table: string, id: string, dek: CryptoKey, dekId: string) {
  const rk = await aes(true, ["encrypt", "decrypt"]);
  const wrapped = await wrapW1(dek, dekId, USER_ID, rkWrappedKeyId(table, id), rk);
  const keyId = rkKeyId(table, id);
  const field = (column: string, v: string) => encryptField(rk, keyId, table, id, column, v);
  return { wrapped, field };
}

// ---- rows --------------------------------------------------------------------------------------
const end = dayStart(TODAY) + DAY_MS; // exclusive
const start = end - 365 * DAY_MS;
const yearStart = dayStart(`${TODAY.slice(0, 4)}-01-01`);
const expected = {
  today: TODAY,
  yearFrom: `${TODAY.slice(0, 4)}-01-01`,
  spendThisYearPaise: Object.fromEntries(CATEGORIES.map((c) => [c, 0])) as Record<SpendCategory, number>,
  txThisYear: 0,
  focusTodayMinutes: 0,
  focusTodaySessions: 0,
  openTasks: 0,
};

type TxPlain = { id: string; at: number; merchant: string; category: SpendCategory; amount: number; note: string | null };
const txPlain: TxPlain[] = [];
for (let i = 0; i < 5000; i++) {
  const category = weighted();
  const at = start + Math.floor(rnd() * (end - start));
  const [lo, hi] = AMOUNT[category];
  let amount = between(lo, hi) * 100 + between(0, 99);
  if (rnd() < 0.02) amount = -amount; // refunds
  const note = rnd() < 0.06 ? pick(TX_NOTES) : null;
  txPlain.push({ id: `tx_${String(i + 1).padStart(5, "0")}`, at, merchant: pick(MERCHANTS[category]), category, amount, note });
}
txPlain.sort((a, b) => a.at - b.at);
for (const t of txPlain) {
  if (t.at >= yearStart && t.at < end) {
    expected.spendThisYearPaise[t.category] += t.amount;
    expected.txThisYear++;
  }
}

type FocusPlain = { id: string; startAt: number; endAt: number; title: string };
const focusPlain: FocusPlain[] = [];
// Today: three fixed sessions with canary titles, the rest spread over the year.
const todayStart = dayStart(TODAY);
const todays: [number, number, string][] = [
  [9 * 60, 95, FOCUS_TITLES[5]!],
  [11 * 60 + 30, 50, FOCUS_TITLES[3]!],
  [15 * 60, 70, FOCUS_TITLES[4]!],
];
for (const [m, dur, title] of todays) {
  const st = todayStart + m * 60_000;
  focusPlain.push({ id: "", startAt: st, endAt: st + dur * 60_000, title });
  expected.focusTodayMinutes += dur;
  expected.focusTodaySessions++;
}
for (let i = 0; i < 997; i++) {
  const day = start + Math.floor(rnd() * 364) * DAY_MS; // never today
  const st = day + between(7 * 60, 21 * 60) * 60_000;
  focusPlain.push({ id: "", startAt: st, endAt: st + between(20, 120) * 60_000, title: pick(FOCUS_TITLES) });
}
focusPlain.sort((a, b) => a.startAt - b.startAt).forEach((f, i) => (f.id = `fs_${String(i + 1).padStart(5, "0")}`));

type TaskPlain = Omit<SeedTask, "rk" | "title" | "notes"> & { title: string; notes: string | null };
const taskPlain: TaskPlain[] = [];
for (let i = 0; i < 2000; i++) {
  const createdAt = start + Math.floor(rnd() * (end - start));
  const r = rnd();
  const status = r < 0.15 ? "open" : r < 0.9 ? "done" : "cancelled";
  if (status === "open") expected.openTasks++;
  taskPlain.push({
    id: i === 0 ? canaries.sample_task.id : `t_${String(i + 1).padStart(5, "0")}`,
    status,
    dueAt: createdAt + between(1, 30) * DAY_MS,
    createdAt,
    updatedAt: createdAt + between(0, 10) * DAY_MS,
    title: i === 0 ? canaries.sample_task.title : pick(TASK_TITLES),
    notes: i === 0 ? canaries.sample_task.notes : pick(TASK_NOTES),
  });
}
if (taskPlain[0]!.status !== "open") {
  taskPlain[0]!.status = "open";
  expected.openTasks++;
}

// ---- encrypt -----------------------------------------------------------------------------------
async function inBatches<T, R>(xs: T[], f: (x: T) => Promise<R>, size = 256): Promise<R[]> {
  const out: R[] = [];
  for (let i = 0; i < xs.length; i += size) out.push(...(await Promise.all(xs.slice(i, i + size).map(f))));
  return out;
}

const t0 = performance.now();
const transactions: SeedTransaction[] = await inBatches(txPlain, async (t) => {
  const r = await newRecord("transactions", t.id, deks.finance, DEK_ID.finance);
  return {
    id: t.id,
    occurredAt: t.at,
    rk: r.wrapped,
    merchant: await r.field("merchant", t.merchant),
    category: await r.field("category", t.category),
    amountPaise: await r.field("amount", String(t.amount)),
    note: t.note === null ? null : await r.field("note", t.note),
  };
});
const focus_sessions: SeedFocusSession[] = await inBatches(focusPlain, async (f) => {
  const r = await newRecord("focus_sessions", f.id, deks.tasks, DEK_ID.tasks);
  return { id: f.id, startAt: f.startAt, endAt: f.endAt, rk: r.wrapped, title: await r.field("title", f.title) };
});
const tasks: SeedTask[] = await inBatches(taskPlain, async (t) => {
  const r = await newRecord("tasks", t.id, deks.tasks, DEK_ID.tasks);
  return {
    ...t,
    rk: r.wrapped,
    title: await r.field("title", t.title),
    notes: t.notes === null ? null : await r.field("notes", t.notes),
  };
});

const seed: Seed = {
  meta: {
    userId: USER_ID,
    today: TODAY,
    version: 1,
    counts: { transactions: transactions.length, focus_sessions: focus_sessions.length, tasks: tasks.length },
  },
  keys: {
    [DEK_ID.finance]: await wrapW1(amk, AMK_ID, USER_ID, DEK_ID.finance, deks.finance),
    [DEK_ID.tasks]: await wrapW1(amk, AMK_ID, USER_ID, DEK_ID.tasks, deks.tasks),
  },
  transactions,
  focus_sessions,
  tasks,
};

mkdirSync(dirname(outSeed), { recursive: true });
mkdirSync(join(appDir, ".seed"), { recursive: true });
const body = JSON.stringify(seed);
writeFileSync(outSeed, body);
const amkRaw = new Uint8Array(await crypto.subtle.exportKey("raw", amk));
writeFileSync(join(appDir, "public/seed/dev-amk.json"), JSON.stringify({ userId: USER_ID, keyId: AMK_ID, amk: b64uEncode(amkRaw) }));
amkRaw.fill(0);
writeFileSync(join(appDir, ".seed/expected.json"), JSON.stringify(expected, null, 2));
// Sizes only; never print content or key material.
console.log(
  `seed: ${transactions.length} tx, ${focus_sessions.length} focus, ${tasks.length} tasks, ` +
    `${(body.length / 1e6).toFixed(2)} MB, encrypted in ${Math.round(performance.now() - t0)} ms`,
);
