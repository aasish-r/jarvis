// Provisional phone numbers from desktop Chromium with DevTools CPU throttling (4x ~ mid-range, 6x ~ low-end).
// CPU throttling only reaches pages, not workers, and not the WebCrypto thread pool, so throttled runs use
// the main-thread engine (in-memory SQLite). The real path (worker + OPFS) runs unthrottled. Decrypt time
// still scales with the throttle because its cost is mostly main-thread JS (promises, base64, key objects).
// `npm test` runs a 1x smoke; `npm run bench` (BENCH=1) runs the full matrix and writes results/.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { expect, test } from "@playwright/test";
import { PROXY, PROXY_TOKEN } from "../playwright.config.ts";

const full = process.env.BENCH === "1";
const matrix: { engine: "worker" | "main"; rate: number }[] = full
  ? [
      { engine: "worker", rate: 1 },
      { engine: "main", rate: 1 },
      { engine: "main", rate: 4 },
      { engine: "main", rate: 6 },
    ]
  : [{ engine: "worker", rate: 1 }];
const results: any[] = [];

for (const { engine, rate } of matrix) {
  test(`bench ${engine} engine, CPU ${rate}x`, async ({ page }) => {
    await page.goto(`/?idle${engine === "main" ? "&engine=main" : ""}`);
    await page.waitForFunction(() => (window as any).__t13?.engine);
    const cdp = await page.context().newCDPSession(page);
    await cdp.send("Emulation.setCPUThrottlingRate", { rate });
    const spin = await page.evaluate(() => {
      const t0 = performance.now();
      let x = 0;
      for (let i = 0; i < 2e7; i++) x = (x * 31 + i) | 0;
      return performance.now() - t0 + (x & 0);
    });
    const r = await page.evaluate(
      (o) => (window as any).__t13.runBench({ seedUrl: (window as any).__t13.seedUrl, reset: true, warmRuns: 3, ...o }),
      { proxy: { url: PROXY, token: PROXY_TOKEN }, label: `${engine}-${rate}x` },
    );
    expect(r.counts.transactions).toBe(5000);
    expect(r.canaries.maskedWithCanaries).toBe(0);
    expect(r.proxyTurn?.error).toBeUndefined();
    expect(r.answersAgree).toBe(true);
    if (engine === "worker") expect(r.open.vfs).toBe("opfs-sahpool");
    results.push({ rate, mainSpinMs: Math.round(spin), ...r });
  });
}

test.afterAll(() => {
  if (!full) return;
  const seed = readFileSync(new URL("../public/seed/year.json", import.meta.url));
  const gz = gzipSync(seed, { level: 6 }).byteLength;
  const out = new URL("../../results/", import.meta.url);
  mkdirSync(out, { recursive: true });
  const ms = (x: number) => Math.round(x);
  const rows = results.map((r) => {
    const q = r.questions;
    const turnPii = (t: any) => Math.round((t.maskMs + t.scanMs + t.rehydrateMs) * 10) / 10;
    return {
      run: r.env.label,
      vfs: r.open.vfs,
      mainSpinMs: r.mainSpinMs,
      syncMs: r.sync.totalMs,
      syncInsertMs: r.sync.insertMs,
      indexBuildMs: r.index.ms,
      foodFirstMs: ms(q.food.first.deviceMs),
      foodColdMs: ms(q.food.cold.deviceMs),
      foodColdDecryptMs: ms(q.food.cold.decryptMs),
      foodWarmMs: ms(q.food.warm.deviceMs),
      foodIndexedColdMs: ms(q.foodIndexed.cold.deviceMs),
      focusColdMs: ms(q.focus.cold.deviceMs),
      focusWarmMs: ms(q.focus.warm.deviceMs),
      tasksColdMs: ms(q.tasks.cold.deviceMs),
      piiMsPerTurn: turnPii(q.tasks.cold),
      proxyTurnMs: r.proxyTurn?.warm ? ms(r.proxyTurn.warm.totalMs) : null,
      proxyTurnDeviceMs: r.proxyTurn?.warm ? ms(r.proxyTurn.warm.deviceMs) : null,
      keyMs: r.key.ms,
    };
  });
  const summary = { generatedAt: new Date().toISOString(), seedBytes: seed.byteLength, seedGzipBytes: gz, rows, raw: results };
  writeFileSync(new URL(`provisional-desktop-${summary.generatedAt.replace(/[:.]/g, "")}.json`, out), JSON.stringify(summary, null, 2) + "\n");
  console.log(JSON.stringify({ seedBytes: seed.byteLength, seedGzipBytes: gz }));
  console.table(rows);
});
