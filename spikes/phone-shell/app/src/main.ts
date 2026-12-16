// Phone chat screen. All DOM writes use textContent (Trusted Types is enforced by the CSP).
import { canaryStats, deps, type ProxyConfig, runBench } from "./bench.ts";
import { mainThreadEngine, WorkerEngine } from "./engine.ts";
import { getAmk, isNative, KeyVault } from "./keys.ts";
import { Conversation } from "./turn.ts";

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const status = (s: string) => ($("status").textContent = s);
const seedUrl = new URL("seed/year.json", document.baseURI).toString();
const params = new URLSearchParams(location.search);

function say(role: "user" | "assistant", text: string, note?: string) {
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  div.textContent = text;
  if (note) {
    const small = document.createElement("small");
    small.textContent = note;
    div.append(small);
  }
  $("log").append(div);
  div.scrollIntoView({ block: "end" });
}

/** Print the bench result where adb can find it: chunked console lines (logcat) and a file (native). */
async function report(result: unknown) {
  const json = JSON.stringify(result);
  const size = 900;
  const n = Math.ceil(json.length / size);
  for (let i = 0; i < n; i++) console.log(`T13RESULT ${i + 1}/${n} ${json.slice(i * size, (i + 1) * size)}`);
  console.log("T13DONE");
  if (isNative()) await KeyVault.saveResult({ json }).catch(() => undefined);
  const pre = $("bench");
  pre.hidden = false;
  pre.textContent = JSON.stringify(result, null, 2);
}

async function start() {
  const engine = params.get("engine") === "main" ? await mainThreadEngine() : new WorkerEngine();
  const launch = isNative() ? await KeyVault.launchArgs() : { bench: false };
  const proxy: ProxyConfig | undefined =
    (params.get("proxy") ?? launch.proxy) ? { url: (params.get("proxy") ?? launch.proxy)!, token: params.get("token") ?? launch.token ?? "" } : undefined;
  const bench = params.has("bench") || launch.bench;

  // Exposed for Playwright and the on-device script.
  (window as any).__t13 = { engine, runBench: (o: Parameters<typeof runBench>[1]) => runBench(engine, o), canaryStats, seedUrl };
  if (params.has("idle")) return; // Playwright drives the engine itself

  if (bench) {
    status("benchmark running…");
    try {
      const reset = params.has("reset") ? params.get("reset") !== "0" : ((launch as { reset?: boolean }).reset ?? true);
      const result = await runBench(engine, { seedUrl, reset, proxy, label: isNative() ? "android-webview" : "browser" });
      await report(result);
      status("benchmark done");
    } catch (e) {
      await report({ error: e instanceof Error ? e.message.slice(0, 120) : "error" });
      status("benchmark failed");
    }
    return;
  }

  const opened = await engine.open();
  let counts = await engine.counts();
  if (counts.transactions === 0) {
    status("first sync…");
    const s = await engine.sync(seedUrl);
    status(`synced ${s.rows} rows, ${(s.bytes / 1e6).toFixed(1)} MB`);
    counts = await engine.counts();
  }
  const key = await getAmk(counts.userId ?? "");
  await engine.setKey(key.amk);
  status(`${opened.vfs} · ${key.source} · ${proxy ? "proxy" : "mock Claude"}`);
  (window as any).__t13.ready = true;

  const conv = new Conversation(counts.today!);
  const ask = async (q: string) => {
    if (!q.trim()) return;
    say("user", q);
    try {
      const { text, timings } = await conv.turn(q, deps(engine, proxy));
      say("assistant", text, `device ${timings.deviceMs.toFixed(0)} ms · decrypt ${timings.decryptMs.toFixed(0)} ms · llm ${timings.llmMs.toFixed(0)} ms`);
    } catch (e) {
      say("assistant", `Sorry, that failed (${e instanceof Error ? e.message.slice(0, 40) : "error"}).`);
    }
  };
  $("ask").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = $<HTMLInputElement>("q");
    const q = input.value;
    input.value = "";
    void ask(q);
  });
  for (const b of document.querySelectorAll<HTMLButtonElement>("#chips button")) b.addEventListener("click", () => void ask(b.dataset.q!));
}

start().catch((e) => status(`error: ${e instanceof Error ? e.message.slice(0, 60) : "unknown"}`));
