// Accessibility in light and dark with axe, on the screens a person meets, at phone and desktop size.
import { expect, type Page, test } from "@playwright/test";
import { finishStarting, open, sampleReady, say, settle, sheet, startOwn, tapOn, violations } from "./support.ts";

for (const theme of ["light", "dark"] as const) {
  test.describe(`axe, ${theme}`, () => {
    const clean = async (page: Page, where: string) => {
      await settle(page);
      expect(await violations(page), `${where} (${theme})`).toEqual([]);
    };

    test("the sample, and what a try says", async ({ page }) => {
      await open(page, { theme });
      await sampleReady(page);
      await clean(page, "sample");
      await tapOn(page, "goa", "2027-01-16");
      await clean(page, "a try that loses a piece");
    });

    test("a try on a weekend with nothing in it, and with money", async ({ page }) => {
      await open(page, { theme });
      await sampleReady(page);
      await tapOn(page, "goa", "2026-12-19");
      await clean(page, "a try that fits");
      await sheet(page)
        .getByRole("button", { name: /^December gets tight/ })
        .click();
      await clean(page, "the money bar open");
    });

    test("starting: the want step, the read preview, the else step, and the resting weeks", async ({ page }) => {
      await open(page, { theme });
      await startOwn(page);
      await clean(page, "what do you want");
      await page.locator(".say-input").fill("Half marathon on 21 Feb, long runs on Saturdays");
      await clean(page, "the device’s reading, shown");
      await page.locator(".say-input").press("Enter");
      await expect(page.getByRole("heading", { name: "What else is coming?" })).toBeVisible();
      await clean(page, "what else is coming");
      await finishStarting(page);
      await clean(page, "resting weeks");
    });

    test("when?, and a money question", async ({ page }) => {
      await open(page, { theme });
      await startOwn(page);
      await say(page, "Trip to Goa sometime in March");
      await expect(page.getByRole("heading", { name: "When?" })).toBeVisible();
      await clean(page, "when?");
      await sheet(page).getByRole("button", { name: "Not sure yet" }).click();
      await say(page, "Maybe a trip to the hills 22 Jan to 24 Jan, 30k");
      await expect(page.locator(".money-ask")).toBeVisible();
      await clean(page, "a money question");
    });

    test("the hidden copy before anything is sent", async ({ page }) => {
      await open(page, { theme, invite: true, config: { claude: true } });
      await startOwn(page);
      await say(page, "Thinking of guitar lessons with Ravi Menon in Indiranagar, ₹4500 a month, call 98450 12345");
      await expect(page.locator(".say-copy")).toBeVisible();
      await clean(page, "the hidden copy");
      await page.getByRole("button", { name: "Show the exact copy" }).click();
      await clean(page, "the exact copy");
    });

    test("keep, bring in more, and what leaves this device", async ({ page }) => {
      await open(page, { theme, invite: true, config: { google: "journeys.apps.example" } });
      await startOwn(page);
      await say(page, "Half marathon on 21 Feb");
      await finishStarting(page);
      await page.getByRole("button", { name: "Bring in more" }).click();
      await clean(page, "bring in more");
      await page.getByRole("button", { name: /Connect Google/ }).click();
      await clean(page, "before Google");
      await page.getByRole("button", { name: "Not now" }).click();
      await page.getByRole("button", { name: "Keep these weeks" }).click();
      await clean(page, "keep, before");
      await page.getByRole("button", { name: "Keep them" }).click();
      await expect(page.getByRole("heading", { name: "Your weeks are kept" })).toBeVisible({ timeout: 15_000 });
      await clean(page, "kept");
      await page.getByRole("button", { name: "Show the code" }).click();
      await clean(page, "kept, code shown");
      await page.getByRole("button", { name: "Done" }).click();
      await page.getByRole("button", { name: "What leaves this device" }).click();
      await clean(page, "what leaves this device");
      await page.getByRole("button", { name: "Delete everything" }).first().click();
      await clean(page, "delete, asked");
    });
  });
}

test("the page keeps its structure: one h1, landmarks, a language, and a name for the page", async ({ page }) => {
  await open(page);
  await sampleReady(page);
  expect(await page.locator("h1").count()).toBe(1);
  expect(await page.locator("html").getAttribute("lang")).toBeTruthy();
  expect(await page.title()).not.toBe("");
  await expect(page.locator("main, [role=main]")).toHaveCount(1);
});

test("reflow: at 320 px wide, the same as 400% zoom, nothing scrolls sideways and the answer is reachable", async ({
  browser,
}) => {
  const ctx = await browser.newContext({ viewport: { width: 320, height: 640 }, locale: "en-IN" });
  const page = await ctx.newPage();
  try {
    await open(page);
    await sampleReady(page);
    await tapOn(page, "goa", "2027-01-16");
    const yes = page.getByRole("button", { name: /^Yes/ });
    await expect(yes).toBeVisible();
    await yes.scrollIntoViewIfNeeded();
    const box = await yes.boundingBox();
    expect(box && box.x >= 0 && box.x + box.width <= 321).toBe(true);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(1);
  } finally {
    await ctx.close();
  }
});

test("reduced motion: a try still works and nothing waits on an animation", async ({ browser, page }) => {
  const ctx = await browser.newContext({
    reducedMotion: "reduce",
    viewport: page.viewportSize() ?? { width: 1280, height: 800 },
  });
  const p = await ctx.newPage();
  try {
    await open(p);
    await sampleReady(p);
    await tapOn(p, "goa", "2027-01-16");
    await expect(p.locator(".ws-sheet .j-sheet__title").first()).toContainText("It fits.");
  } finally {
    await ctx.close();
  }
});
