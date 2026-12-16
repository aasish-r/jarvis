// Prints the headline numbers from one or more bench result files (browser or device). Numbers only.
import { readFileSync } from "node:fs";

const r1 = (x) => (x == null ? "-" : Math.round(x));
for (const f of process.argv.slice(2)) {
  const r = JSON.parse(readFileSync(f, "utf8"));
  if (r.error) {
    console.log(`${f}: bench error ${r.error}`);
    continue;
  }
  const q = r.questions;
  const rows = [
    ["engine / vfs", `${r.env.engine} / ${r.open.vfs}${r.open.vfsError ? ` (${r.open.vfsError})` : ""}`],
    ["key source (first run)", `${r.key.source} (${r.key.firstRun}) ${r1(r.key.ms)} ms, keystore ${r1(r.key.keystoreMs)} ms, native ${r1(r.key.nativeMs)} ms`],
    ["sync total / parse / insert ms", r.sync.skipped ? "skipped (cache present)" : `${r.sync.totalMs} / ${r.sync.parseMs} / ${r.sync.insertMs} (${(r.sync.bytes / 1e6).toFixed(2)} MB)`],
    ["db bytes / storage persisted", `${r.counts.dbBytes} / ${r.storage.persisted} (quota ${r.storage.quota})`],
    ["food per-record first / cold / warm ms", `${r1(q.food.first.deviceMs)} / ${r1(q.food.cold.deviceMs)} / ${r1(q.food.warm.deviceMs)} (decrypt ${r1(q.food.cold.decryptMs)}, ${q.food.cold.decrypts} decrypts, ${q.food.cold.unwraps} unwraps)`],
    ["index build ms / blob bytes", `${r.index.ms} / ${r.index.blobBytes}`],
    ["food indexed cold / warm ms", `${r1(q.foodIndexed.cold.deviceMs)} / ${r1(q.foodIndexed.warm.deviceMs)}`],
    ["focus today cold / warm ms", `${r1(q.focus.cold.deviceMs)} / ${r1(q.focus.warm.deviceMs)}`],
    ["tasks open cold ms", r1(q.tasks.cold.deviceMs)],
    ["PII mask+scan+rehydrate ms/turn", (q.tasks.cold.maskMs + q.tasks.cold.scanMs + q.tasks.cold.rehydrateMs).toFixed(1)],
    ["proxy turn total / device ms", r.proxyTurn?.warm ? `${r1(r.proxyTurn.warm.totalMs)} / ${r1(r.proxyTurn.warm.deviceMs)}` : r.proxyTurn?.error ?? "not run"],
    ["canaries plain>0 / masked", `${r.canaries.plainWithCanaries} / ${r.canaries.maskedWithCanaries}`],
    ["answers agree (index vs per-record)", r.answersAgree],
  ];
  console.log(`\n== ${f} (${r.env.label}, ${r.env.ua.match(/Chrome\/[\d.]+/)?.[0] ?? ""})`);
  for (const [k, v] of rows) console.log(`  ${k.padEnd(40)} ${v}`);
}
