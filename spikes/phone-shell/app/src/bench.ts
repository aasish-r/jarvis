// Benchmark screen logic: initial sync, three on-device questions (cold and warm), optional full turn
// through the proxy. Returns numbers and counts only, never content.
import { countCanaries } from "./canary.ts";
import type { Engine, SyncResult } from "./engine.ts";
import { getAmk } from "./keys.ts";
import { mockClaude } from "./mock-claude.ts";
import { Conversation, type TurnDeps, type TurnTimings } from "./turn.ts";

export const mockFetch: typeof fetch = async (_url, init) =>
  new Response(JSON.stringify(mockClaude(JSON.parse(String(init?.body)))), {
    status: 200,
    headers: { "content-type": "application/json" },
  });

export interface ProxyConfig {
  url: string;
  token: string;
}

export const QUESTIONS = {
  food: "How much did I spend on food this year?",
  focus: "How many hours did I focus today?",
  tasks: "What tasks are still open?",
} as const;

export interface CanaryStats {
  /** Tool outputs whose plaintext contained at least one canary (masking had work to do). */
  plainWithCanaries: number;
  /** Masked tool results that still contained a canary. Must be 0. */
  maskedWithCanaries: number;
  toolOutputs: number;
}

export const canaryStats: CanaryStats = { plainWithCanaries: 0, maskedWithCanaries: 0, toolOutputs: 0 };

export function inspect(plain: unknown, masked: string): void {
  canaryStats.toolOutputs++;
  if (countCanaries(JSON.stringify(plain)) > 0) canaryStats.plainWithCanaries++;
  if (countCanaries(masked) > 0) canaryStats.maskedWithCanaries++;
}

export function deps(engine: Engine, proxy?: ProxyConfig): TurnDeps {
  return proxy
    ? {
        fetch: (...a) => fetch(...a),
        url: new URL("/v1/messages", proxy.url).toString(),
        headers: { authorization: `Bearer ${proxy.token}` },
        runTool: engine.tool,
        inspect,
      }
    : { fetch: mockFetch, url: "mock://claude", runTool: engine.tool, inspect };
}

const median = (xs: TurnTimings[]) => [...xs].sort((a, b) => a.deviceMs - b.deviceMs)[Math.floor(xs.length / 2)]!;
const round = (t: TurnTimings) => Object.fromEntries(Object.entries(t).map(([k, v]) => [k, Math.round(v * 10) / 10])) as unknown as TurnTimings;

/** Numbers-only facts from an answer, to compare paths (the data is fake, but keep content out of results). */
function facts(text: string): number[] {
  return [...text.matchAll(/(\d+(?:\.\d+)?)/g)].map((m) => Number(m[1]));
}

export interface BenchOptions {
  seedUrl: string;
  /** Wipe the cache first (initial sync on a new device). */
  reset: boolean;
  proxy?: ProxyConfig;
  warmRuns?: number;
  label?: string;
}

export async function runBench(engine: Engine, opts: BenchOptions) {
  const started = performance.now(); // ms since this page's navigation start
  const env = {
    label: opts.label ?? "",
    engine: engine.mode,
    ua: navigator.userAgent,
    cores: navigator.hardwareConcurrency,
    deviceMemoryGb: (navigator as any).deviceMemory ?? null,
    opfs: typeof navigator.storage?.getDirectory === "function",
  };
  const open = await engine.open();
  let sync: (SyncResult & { skipped?: boolean }) | { skipped: true };
  if (opts.reset) {
    await engine.reset();
    sync = await engine.sync(opts.seedUrl);
  } else {
    const c = await engine.counts();
    sync = c.transactions > 0 ? { skipped: true } : await engine.sync(opts.seedUrl);
  }
  const counts = await engine.counts();
  const est = await navigator.storage?.estimate?.();
  const storage = {
    usage: est?.usage ?? null,
    quota: est?.quota ?? null,
    persisted: (await navigator.storage?.persisted?.()) ?? null,
    persistGranted: (await navigator.storage?.persist?.().catch(() => null)) ?? null,
  };
  await engine.dropIndex(); // per-record path first; the index is measured separately below
  const keyT0 = performance.now();
  const key = await getAmk(counts.userId ?? "");
  await engine.setKey(key.amk);
  const keyTotalMs = performance.now() - keyT0;

  const today = counts.today!;
  const runs = opts.warmRuns ?? 3;
  const turn = async (q: string) => (await new Conversation(today).turn(q, deps(engine))).timings;
  /** Cold = caches dropped before each run (first one also has a cold JIT); warm = plaintext cached in memory. */
  const measure = async (q: string) => {
    const cold: TurnTimings[] = [];
    for (let i = 0; i < runs; i++) {
      await engine.dropCaches();
      cold.push(await turn(q));
    }
    const warm: TurnTimings[] = [];
    for (let i = 0; i < runs; i++) warm.push(await turn(q));
    return { first: round(cold[0]!), cold: round(median(cold)), warm: round(median(warm)) };
  };
  const questions: Record<string, { first: TurnTimings; cold: TurnTimings; warm: TurnTimings }> = {};
  for (const [name, q] of Object.entries(QUESTIONS)) questions[name] = await measure(q);
  const answer = facts((await new Conversation(today).turn(QUESTIONS.food, deps(engine))).text).slice(0, 2);

  // Mitigation: the device-local index (one blob under a device key), built once after sync.
  const index = await engine.buildIndex();
  questions.foodIndexed = await measure(QUESTIONS.food);
  const answerIndexed = facts((await new Conversation(today).turn(QUESTIONS.food, deps(engine))).text).slice(0, 2);

  let proxyTurn: { cold: TurnTimings; warm: TurnTimings } | { error: string } | undefined;
  if (opts.proxy) {
    try {
      await engine.dropCaches();
      const cold = await new Conversation(today).turn(QUESTIONS.food, deps(engine, opts.proxy));
      const warm: TurnTimings[] = [];
      for (let i = 0; i < runs; i++) warm.push((await new Conversation(today).turn(QUESTIONS.food, deps(engine, opts.proxy))).timings);
      proxyTurn = { cold: round(cold.timings), warm: round(median(warm)) };
    } catch (e) {
      proxyTurn = { error: e instanceof Error ? e.message.slice(0, 60) : "error" };
    }
  }

  return {
    env,
    open: { ...open, ms: Math.round(open.ms) },
    key: {
      source: key.source,
      firstRun: key.firstRun,
      ms: Math.round(key.ms * 10) / 10,
      keystoreMs: key.keystoreMs,
      nativeMs: key.nativeMs,
      totalWithSetKeyMs: Math.round(keyTotalMs * 10) / 10,
    },
    sync: Object.fromEntries(Object.entries(sync).map(([k, v]) => [k, typeof v === "number" ? Math.round(v) : v])),
    counts,
    storage,
    questions,
    index: { ...index, ms: Math.round(index.ms) },
    answersAgree: JSON.stringify(answer) === JSON.stringify(answerIndexed),
    proxyTurn,
    canaries: { ...canaryStats },
    pageStartToBenchMs: Math.round(started),
    totalMs: Math.round(performance.now() - started),
  };
}

export type BenchResult = Awaited<ReturnType<typeof runBench>>;
