// Shared helpers for the T8 e2e scripts (#623). Node 24, no dependencies.
// Reads the deployed Worker URL and spike token from SPIKE_PROPERTIES (a chmod-600 file outside git).
// Never prints the token or a key.
import { readFileSync, writeFileSync, chmodSync, existsSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
export const canaries = JSON.parse(readFileSync(join(here, "../contracts/canaries.json"), "utf8"));

export function loadProps() {
  const path = process.env.SPIKE_PROPERTIES;
  if (!path) throw new Error("set SPIKE_PROPERTIES to the spike.properties file");
  const props = Object.fromEntries(
    readFileSync(path, "utf8")
      .split("\n")
      .filter((l) => l.includes("="))
      .map((l) => [l.slice(0, l.indexOf("=")).trim(), l.slice(l.indexOf("=") + 1).trim()]),
  );
  for (const k of ["workerUrl", "spikeToken"]) if (!props[k]) throw new Error(`spike.properties: missing ${k}`);
  return { ...props, path };
}

/** Run state passed from s5 to s8 (userId and the throwaway DEK), chmod 600, next to the properties file. */
export function statePath(props) {
  return process.env.E2E_STATE ?? join(dirname(props.path), "e2e-state.json");
}
export function saveState(props, state) {
  const p = statePath(props);
  writeFileSync(p, JSON.stringify(state), { mode: 0o600 });
  chmodSync(p, 0o600);
}
export function loadState(props) {
  const p = statePath(props);
  if (!existsSync(p)) throw new Error("no e2e state: run s5.mjs first");
  return JSON.parse(readFileSync(p, "utf8"));
}
export function dropState(props) {
  rmSync(statePath(props), { force: true });
}

export const timings = [];

/** One API call. Records wall time; flags Cloudflare resource-limit errors (1102) instead of throwing on them. */
export function client(props, userId) {
  return async function api(method, path, body, label = `${method} ${path}`) {
    const t0 = performance.now();
    const res = await fetch(`${props.workerUrl}/v1/spike/u/${userId}${path}`, {
      method,
      headers: { authorization: `Bearer ${props.spikeToken}`, "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const text = await res.text();
    const ms = performance.now() - t0;
    const cpuLimit = res.status >= 500 && /1102|exceeded (its )?(cpu|resource)/i.test(text);
    timings.push({ label, status: res.status, ms, cpuLimit });
    let json;
    try {
      json = JSON.parse(text);
    } catch {
      json = { nonJson: true, status: res.status, cpuLimit };
    }
    return { status: res.status, body: json, raw: text, ms, cpuLimit };
  };
}

export function b64uEncode(bytes) {
  return Buffer.from(bytes).toString("base64url");
}
export function b64uDecode(s) {
  return new Uint8Array(Buffer.from(s, "base64url"));
}

/** crypto.md §2 field decryption, done here on the client: the server is not asked to decrypt. */
export async function decryptField(dekB64u, table, rowId, column, stored) {
  const [tag, keyId, ivB64, ctB64] = stored.split(".");
  if (tag !== "f1" || keyId !== "dek:tasks:1") throw new Error("bad envelope");
  const key = await crypto.subtle.importKey("raw", b64uDecode(dekB64u), { name: "AES-GCM" }, false, ["decrypt"]);
  const pt = await crypto.subtle.decrypt(
    {
      name: "AES-GCM",
      iv: b64uDecode(ivB64),
      additionalData: new TextEncoder().encode(`jarvis-field-v1|${table}|${rowId}|${column}|${keyId}`),
      tagLength: 128,
    },
    key,
    b64uDecode(ctB64),
  );
  return new TextDecoder("utf-8", { fatal: true }).decode(pt);
}

/** Canary strings found in s: case-insensitive, plus digits-only form for numeric canaries. Returns types only. */
export function canaryHits(s) {
  const lower = s.toLowerCase();
  const digits = s.replace(/\D/g, "");
  const hits = [];
  const groups = { ...canaries.never_send, ...canaries.pseudonymise };
  for (const [type, values] of Object.entries(groups)) {
    for (const v of values) {
      const d = v.replace(/\D/g, "");
      const numeric = d.length >= 10 && d === v.replace(/[\s+]/g, "");
      if (lower.includes(v.toLowerCase()) || (numeric && digits.includes(d))) hits.push(type);
    }
  }
  return [...new Set(hits)];
}

export const results = [];
export function check(name, ok, detail = "") {
  results.push({ name, ok });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  (${detail})` : ""}`);
  return ok;
}

export function printTimings() {
  const ms = timings.map((t) => t.ms).sort((a, b) => a - b);
  const pct = (p) => ms[Math.min(ms.length - 1, Math.ceil((p / 100) * ms.length) - 1)];
  console.log("\nrequest timings (client wall time, ms):");
  for (const t of timings) console.log(`  ${t.ms.toFixed(0).padStart(6)}  ${t.status}  ${t.label}${t.cpuLimit ? "  CPU-LIMIT (re-run on Paid)" : ""}`);
  if (ms.length) console.log(`  n=${ms.length} p50=${pct(50).toFixed(0)} p90=${pct(90).toFixed(0)} max=${ms.at(-1).toFixed(0)}`);
  const cpu = timings.filter((t) => t.cpuLimit).length;
  console.log(`  Free-plan CPU-limit errors: ${cpu}`);
}

export function finish() {
  printTimings();
  const failed = results.filter((r) => !r.ok);
  console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
  process.exitCode = failed.length ? 1 : 0;
}

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
