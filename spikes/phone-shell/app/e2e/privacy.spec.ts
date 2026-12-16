// AC6 for the phone path: capture every request leaving the app (page and worker) while it answers
// questions whose tool outputs carry canaries. No canary may appear in any URL, header or body.
import { expect, type Request, test } from "@playwright/test";
import { countCanaries } from "../src/canary.ts";
import { PROXY, PROXY_TOKEN } from "../playwright.config.ts";

test("no canary ever appears in a request leaving the app", async ({ page, context }) => {
  const out: { url: string; headers: Record<string, string>; body: string }[] = [];
  const pending: Promise<unknown>[] = [];
  const capture = (r: Request) =>
    pending.push(
      (async () => out.push({ url: r.url(), headers: await r.allHeaders(), body: r.postDataBuffer()?.toString("utf8") ?? "" }))(),
    );
  context.on("request", capture);
  let seedCanaries = -1;
  page.on("response", async (r) => {
    if (r.url().endsWith("/seed/year.json")) seedCanaries = countCanaries((await r.body()).toString("utf8"));
  });

  await page.goto(`/?proxy=${encodeURIComponent(PROXY)}&token=${PROXY_TOKEN}`);
  await page.waitForFunction(() => (window as any).__t13?.ready === true, null, { timeout: 60_000 });
  await expect(page.locator("#status")).toContainText("opfs-sahpool");

  const replies = page.locator(".msg.assistant");
  for (const [i, label] of ["Food this year", "Focus today", "Open tasks"].entries()) {
    await page.getByRole("button", { name: label }).click();
    await expect(replies).toHaveCount(i + 1, { timeout: 60_000 });
  }
  // The user's own words carry identifiers too: masked before they leave.
  await page.getByLabel("Message").fill("Remind me to pay Rohan Iyer back, card 4110739000499717 and PAN BQKPR4821K");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(replies).toHaveCount(4, { timeout: 60_000 });

  // Answers were rehydrated on the device: the PAN canary from today's focus session is back in the UI.
  await expect(replies.nth(1)).toContainText("BQKPR4821K");
  await expect(replies.nth(0)).toContainText("₹");
  await Promise.all(pending);

  const toProxy = out.filter((r) => r.url.startsWith(PROXY));
  expect(toProxy.filter((r) => r.url.endsWith("/v1/messages") && r.body).length).toBe(7); // 3 questions x 2 rounds + 1
  expect(out.some((r) => r.url.endsWith("/seed/year.json"))).toBe(true); // worker requests are captured too
  for (const r of out) {
    expect(countCanaries(r.url), "url").toBe(0);
    expect(countCanaries(JSON.stringify(r.headers)), "headers").toBe(0);
    expect(countCanaries(r.body), `body of ${new URL(r.url).pathname}`).toBe(0);
  }
  // The masking had real work: plaintext tool outputs carried canaries, the masked results did not.
  const stats = await page.evaluate(() => ({ ...(window as any).__t13.canaryStats }));
  expect(stats.plainWithCanaries).toBeGreaterThan(0);
  expect(stats.maskedWithCanaries).toBe(0);
  // The synced seed is ciphertext: no canary at rest either.
  expect(seedCanaries).toBe(0);

  // Server side: the proxy's content-free log and the mock upstream agree.
  const log = (await (await fetch(`${PROXY}/log`, { headers: { authorization: `Bearer ${PROXY_TOKEN}` } })).json()) as any[];
  const forwarded = log.filter((e) => e.outcome === "forwarded");
  expect(forwarded.length).toBeGreaterThanOrEqual(7);
  expect(log.every((e) => e.canaryHits === 0 && e.detectorHits === 0)).toBe(true);
  const upstream = (await (await fetch("http://127.0.0.1:8788/stats")).json()) as any;
  expect(upstream.canaryHits).toBe(0);
  expect(upstream.missingKey).toBe(0);
});
