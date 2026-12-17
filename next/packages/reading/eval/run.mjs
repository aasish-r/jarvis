// Runs the 40 eval sentences and prints which fail.
//
//   node packages/reading/eval/run.mjs            the device reader alone (no network)
//   READ_URL=http://localhost:8787/api/read INVITE_CODE=… node packages/reading/eval/run.mjs --claude
//                                                 the masked copy through a local Worker to Claude
//
// The Worker needs ANTHROPIC_API_KEY and INVITE_CODES (in apps/web/.dev.vars). Claude mode sends every sentence,
// even ones the device could read, so it measures Claude alone. Node 24 runs the TypeScript sources directly.
import { readFileSync } from "node:fs";
import { checkReply, hide, readHere, toReading } from "../src/index.ts";
import { grade } from "./grade.ts";

const file = process.argv.find((a) => a.endsWith(".json")) ?? "sentences.json";
const data = JSON.parse(readFileSync(new URL(`./${file}`, import.meta.url), "utf8"));
const claude = process.argv.includes("--claude");
const url = process.env.READ_URL ?? "http://localhost:8787/api/read";
const code = process.env.INVITE_CODE ?? "";
if (claude && !code) {
  console.error("Set INVITE_CODE to one of the Worker's INVITE_CODES.");
  process.exit(2);
}

let n = 0;
const ctx = { today: data.today, items: data.items, id: () => `id${n++}` };

async function viaClaude(text) {
  const h = hide(text, ctx.items);
  const request = { code, today: ctx.today, ...h.body };
  const res = await fetch(url, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(request),
  });
  const body = await res.json().catch(() => null);
  if (!res.ok) return { reading: null, note: `HTTP ${res.status} ${body?.error ?? ""}` };
  const reply = checkReply(body, request);
  if (!reply) return { reading: null, note: "reply failed the device checks" };
  return { reading: toReading(reply, ctx, h.values, h.wantIds), note: "" };
}

const tally = { right: 0, declined: 0, wrong: 0 };
for (const s of data.sentences) {
  const { reading, note } = claude ? await viaClaude(s.text) : { reading: readHere(s.text, ctx), note: "" };
  const g = grade(s.expect, reading);
  tally[g.outcome]++;
  if (g.outcome !== "right") console.log(`${g.outcome.toUpperCase().padEnd(8)} ${s.text}${note ? `  (${note})` : ""}`);
  for (const w of g.why) console.log(`         ${w}`);
}
console.log(
  `\n${claude ? "Claude" : "Device"}: ${tally.right} right, ${tally.declined} declined, ${tally.wrong} wrong, of ${data.sentences.length}.`,
);
process.exit(tally.wrong && !claude ? 1 : 0);
