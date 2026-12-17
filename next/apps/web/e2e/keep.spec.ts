// AC9 and AC10: keeping weeks needs no account, a second device opens them with the code, the server holds no
// readable text, and "Delete everything" leaves nothing in the browser or on the server. Then reload and offline.
import { expect, type Page, test } from "@playwright/test";
import {
  databases,
  everythingStored,
  finishStarting,
  open,
  pieces,
  START,
  savedWhen,
  say,
  serverHolds,
  sheet,
  startOwn,
  stored,
  watch,
} from "./support.ts";

/** A phrase that exists nowhere else, so finding it on the server would mean the server can read the weeks. */
const MARK = "Zebra pottery fair";
const note = (page: Page) => page.locator(".top-note");

/** Own weeks with one marked thing in them, then kept. Returns the code and the link. */
async function keepFrom(page: Page) {
  await startOwn(page);
  await say(page, `${MARK} on 6 Feb`);
  await finishStarting(page);
  await page.getByRole("button", { name: "Keep these weeks" }).click();
  await page.getByRole("button", { name: "Keep them" }).click();
  await expect(page.getByRole("heading", { name: "Your weeks are kept" })).toBeVisible({ timeout: 15_000 });
  await expect(sheet(page)).toContainText(/In step, just now|In step, \d+ min ago/);
  await page.getByRole("button", { name: "Show the code" }).click();
  const code = (await page.locator(".keep-code [aria-hidden]").innerText()).trim();
  expect(code).toMatch(/^[0-9A-Z]{36}$|^([0-9A-Z]{4}[ -]){8}[0-9A-Z]{4}$/);
  const link = `${new URL(page.url()).origin}/#keep=${code.replace(/[\s-]/g, "")}`;
  return { code: code.replace(/[\s-]/g, ""), link };
}

async function otherDevice(page: Page, browser: import("@playwright/test").Browser, offline = false) {
  const ctx = await browser.newContext({
    viewport: page.viewportSize() ?? { width: 1280, height: 800 },
    locale: "en-IN",
    timezoneId: "Asia/Kolkata",
    serviceWorkers: "block",
    offline,
  });
  return { ctx, other: await ctx.newPage() };
}

/**
 * Open "What leaves this device", ask to delete everything and say yes. The weeks are given a moment to be saved
 * first, as a person would: nobody changes something and deletes it all in the same tenth of a second.
 */
async function deleteEverything(page: Page) {
  await savedWhen(page, (r) => r.items.length > 0 && r.step === null);
  await page.getByRole("button", { name: "What leaves this device" }).click();
  await page.getByRole("button", { name: "Delete everything" }).first().click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete everything" }).click();
}

/**
 * A link never opens weeks by itself: it shows what is in them and asks. Say they are yours, optionally bringing
 * this device's own things along.
 */
async function theyAreMine(page: Page, bring = false) {
  await expect(page.getByRole("heading", { name: "Are these yours?" })).toBeVisible({ timeout: 15_000 });
  if (bring) await page.getByRole("button", { name: /^Bring my / }).click();
  await page.getByRole("button", { name: "Yes, open them" }).click();
}

/** Make the page notice it is time to sync, as it does when it comes back to the front. */
const wake = (page: Page) => page.evaluate(() => window.dispatchEvent(new Event("online")));

test.describe("AC9: keeping needs no account", () => {
  test("without an invite there is no “Keep them”, and the sheet says why", async ({ page }) => {
    await open(page);
    await startOwn(page);
    await say(page, "Half marathon on 21 Feb");
    await finishStarting(page);
    await page.getByRole("button", { name: "Keep these weeks" }).click();
    await expect(sheet(page)).toContainText("Making a keep needs an invite link for now.");
    await expect(page.getByRole("button", { name: "Keep them" })).toHaveCount(0);
    expect(serverHolds().text).not.toContain("Half marathon");
  });

  test("no sign-in, no email and no password is asked for anywhere on the way", async ({ page }) => {
    await open(page, { invite: true });
    await keepFrom(page);
    await expect(page.locator("input[type=email], input[type=password]")).toHaveCount(0);
    await expect(page.locator("body")).not.toContainText(/sign in|log in|password|create an account|e-?mail address/i);
  });

  test("the invite is taken out of the address at once, and the code is shown only on request", async ({ page }) => {
    await open(page, { invite: true });
    await expect(page.locator("[data-tray=goa]")).toBeVisible();
    expect(page.url()).not.toContain("code=");
    expect(await page.evaluate(() => location.hash)).toBe("");
    const { code } = await keepFrom(page);
    // The code is never in the address, and the page hides it until asked.
    expect(page.url()).not.toContain(code);
    await page.getByRole("button", { name: "Hide the code" }).click();
    await expect(page.locator(".keep-code")).toHaveCount(0);
  });

  test("the server’s tables hold locked records and no readable text", async ({ page }) => {
    const before = serverHolds().records;
    const net = watch(page);
    await open(page, { invite: true });
    const { code } = await keepFrom(page);
    await expect.poll(() => serverHolds().records).toBeGreaterThan(before);
    const held = serverHolds();
    for (const w of [MARK, "Zebra", "pottery", "6 Feb", "2027-02-06", "Half marathon", "title", code])
      expect(held.text, `${w} is readable on the server`).not.toContain(w);
    // Nor did the page ever send any of it in the clear.
    expect(
      net
        .api()
        .filter((s) => s.url.pathname.startsWith("/api/vault"))
        .some((s) => /Zebra|pottery|2027-02/i.test(s.body + s.url.search)),
    ).toBe(false);
    // And the code itself was never in a request.
    expect(JSON.stringify(net.all.map((s) => [s.url.href, s.body, s.headers]))).not.toContain(code);
  });

  test("a second device opens the same weeks from the link, and nothing needs signing in", async ({
    page,
    browser,
  }) => {
    await open(page, { invite: true });
    const { link } = await keepFrom(page);
    const { ctx, other } = await otherDevice(page, browser);
    try {
      await other.goto(START + new URL(link).hash);
      // Before anything opens: what is inside, and who can see it.
      await expect(other.getByRole("heading", { name: "Are these yours?" })).toBeVisible({ timeout: 15_000 });
      // The count, when, and the names in them, so the person can tell whether these are theirs.
      await expect(other.locator(".ws-sheet")).toContainText("Weeks with 1 thing, last changed today:");
      await expect(other.locator(".keep-titles")).toContainText(MARK);
      await expect(other.locator(".ws-sheet")).toContainText("Whoever has this link sees everything in them");
      await theyAreMine(other);
      await expect(other.getByRole("heading", { name: "Your weeks" })).toBeVisible({ timeout: 15_000 });
      await expect(other.locator(".top-note")).toContainText("Your kept weeks are here.");
      await expect.poll(async () => (await pieces(other)).some((l) => l.startsWith(MARK))).toBe(true);
      // The code left the address.
      expect(await other.evaluate(() => location.hash)).toBe("");
      expect(other.url()).not.toContain("keep=");
    } finally {
      await ctx.close();
    }
  });

  test("a link to empty weeks says to open them only if you made them", async ({ page, browser }) => {
    await open(page, { invite: true });
    const { link } = await keepFrom(page);
    await page.getByRole("button", { name: "Done" }).click();
    await page
      .getByLabel(new RegExp(`^${MARK}, `))
      .first()
      .click();
    await sheet(page)
      .getByRole("button", { name: /^Remove / })
      .first()
      .click();
    await expect.poll(async () => (await pieces(page)).some((l) => l.startsWith(MARK))).toBe(false);
    await page.getByRole("button", { name: "Kept" }).click();
    await expect
      .poll(
        async () => {
          await wake(page);
          return sheet(page).innerText();
        },
        { timeout: 20_000 },
      )
      .toMatch(/In step, /);
    const { ctx, other } = await otherDevice(page, browser);
    try {
      await other.goto(START + new URL(link).hash);
      await expect(other.getByRole("heading", { name: "Are these yours?" })).toBeVisible({ timeout: 15_000 });
      await expect(other.locator(".keep-empty")).toHaveText(
        "Nothing is in these weeks yet. Only open them if you made them.",
      );
    } finally {
      await ctx.close();
    }
  });

  test("both devices stay in step: a change on either shows on the other", async ({ page, browser }) => {
    await open(page, { invite: true });
    const { link } = await keepFrom(page);
    await page.getByRole("button", { name: "Done" }).click();
    const { ctx, other } = await otherDevice(page, browser);
    try {
      await other.goto(START + new URL(link).hash);
      await theyAreMine(other);
      await expect.poll(async () => (await pieces(other)).some((l) => l.startsWith(MARK))).toBe(true);
      // On the second device: add something, then close the keep sheet.
      await say(other, "Dentist on 12 Jan");
      await expect.poll(async () => (await pieces(other)).some((l) => l.startsWith("Dentist"))).toBe(true);
      await expect
        .poll(() => savedWhen(other, (r) => r.items.some((i) => i.title === "Dentist")).then((r) => !!r))
        .toBe(true);
      // Back on the first, it arrives when the page wakes.
      await expect
        .poll(
          async () => {
            await wake(page);
            return (await pieces(page)).some((l) => l.startsWith("Dentist"));
          },
          { timeout: 20_000 },
        )
        .toBe(true);
      // And the other way round.
      await say(page, "Ravi’s visit on 20 Jan to 21 Jan");
      await expect
        .poll(
          async () => {
            await wake(other);
            return (await pieces(other)).some((l) => l.startsWith("Ravi’s visit"));
          },
          { timeout: 20_000 },
        )
        .toBe(true);
    } finally {
      await ctx.close();
    }
  });

  test("the code can be typed on the other device instead of opening a link", async ({ page, browser }) => {
    await open(page, { invite: true });
    const { code } = await keepFrom(page);
    const { ctx, other } = await otherDevice(page, browser);
    try {
      await open(other);
      await startOwn(other);
      // A device with nothing yet of its own can type the code.
      await say(other, "Half marathon on 21 Feb");
      await finishStarting(other);
      await savedWhen(other, (r) => r.items.length > 0 && r.step === null);
      await other.getByRole("button", { name: "Keep these weeks" }).click();
      await other.getByRole("button", { name: "I have a code" }).click();
      await other.getByLabel("Your code").fill(code.match(/.{1,4}/g)?.join(" ") ?? code);
      await other.getByRole("button", { name: "Open", exact: true }).click();
      // A typed code is looked at first too; this device's own things join only when the person says so.
      await theyAreMine(other, true);
      await expect
        .poll(async () => (await pieces(other)).some((l) => l.startsWith(MARK)), { timeout: 20_000 })
        .toBe(true);
      // What was already on that device joined them, because it was asked for.
      await expect.poll(async () => (await pieces(other)).some((l) => l.startsWith("Half marathon"))).toBe(true);
    } finally {
      await ctx.close();
    }
  });

  test("a link opened on a new device with no network says it could not be reached, in words", async ({
    page,
    browser,
  }) => {
    await open(page, { invite: true });
    const { link } = await keepFrom(page);
    const { ctx, other } = await otherDevice(page, browser);
    try {
      await other.route("**/api/vault/**", (r) => r.abort());
      await other.goto(START + new URL(link).hash);
      // Whatever the page shows first, the person must be told the weeks did not open.
      await expect(other.locator("body")).toContainText(/couldn’t reach|can’t reach|offline|try again/i, {
        timeout: 15_000,
      });
    } finally {
      await ctx.close();
    }
  });

  test("a mistyped code is caught on the device, before any request is made", async ({ page }) => {
    const net = watch(page);
    await open(page, { invite: true });
    await startOwn(page);
    await say(page, "Half marathon on 21 Feb");
    await finishStarting(page);
    await page.getByRole("button", { name: "Keep these weeks" }).click();
    await page.getByRole("button", { name: "I have a code" }).click();
    net.clear();
    await page.getByLabel("Your code").fill("0123 4567 89AB CDEF GHJK MNPQ RSTV WXYZ 0123");
    await expect(page.getByRole("button", { name: "Open", exact: true })).toBeDisabled();
    await expect(sheet(page).locator(".j-field__hint")).toContainText(/typo|doesn’t|check|mistake|wrong/i);
    expect(net.api().filter((s) => s.url.pathname.startsWith("/api/vault"))).toHaveLength(0);
  });

  test("opening a link on a device with its own weeks asks first, and “No” leaves both alone", async ({
    page,
    browser,
  }) => {
    await open(page, { invite: true });
    const { link } = await keepFrom(page);
    const { ctx, other } = await otherDevice(page, browser);
    try {
      await open(other);
      await startOwn(other);
      await say(other, "Dentist on 12 Jan");
      await finishStarting(other);
      await savedWhen(other, (r) => r.items.length > 0 && r.step === null);
      await other.goto("about:blank");
      await other.goto(START + new URL(link).hash);
      await expect(other.getByRole("heading", { name: "Are these yours?" })).toBeVisible({ timeout: 15_000 });
      // Nothing of this device's goes along unless chosen, and the sheet says what would happen to it.
      await expect(other.getByRole("button", { name: "Bring my 1 thing too" })).toHaveAttribute(
        "aria-pressed",
        "false",
      );
      await expect(other.locator(".ws-sheet")).toContainText("Your 1 thing here will be replaced.");
      await other.getByRole("button", { name: "No", exact: true }).click();
      expect((await pieces(other)).some((l) => l.startsWith(MARK))).toBe(false);
      expect((await pieces(other)).some((l) => l.startsWith("Dentist"))).toBe(true);
    } finally {
      await ctx.close();
    }
  });

  test("opening the kept weeks on a device with its own, and choosing to bring them, loses neither", async ({
    page,
    browser,
  }) => {
    await open(page, { invite: true });
    const { link } = await keepFrom(page);
    const { ctx, other } = await otherDevice(page, browser);
    try {
      await open(other);
      await startOwn(other);
      await say(other, "Dentist on 12 Jan");
      await finishStarting(other);
      await savedWhen(other, (r) => r.items.length > 0 && r.step === null);
      await other.goto("about:blank");
      await other.goto(START + new URL(link).hash);
      await theyAreMine(other, true);
      await expect
        .poll(async () => (await pieces(other)).some((l) => l.startsWith(MARK)), { timeout: 20_000 })
        .toBe(true);
      expect((await pieces(other)).some((l) => l.startsWith("Dentist"))).toBe(true);
    } finally {
      await ctx.close();
    }
  });

  test("a device with a keep of its own is shown that keep’s code before another link can replace it", async ({
    page,
    browser,
  }) => {
    await open(page, { invite: true });
    const { link } = await keepFrom(page);
    const { ctx, other } = await otherDevice(page, browser);
    try {
      await open(other, { invite: true });
      const { code: mine } = await keepFrom(other);
      await other.goto("about:blank");
      await other.goto(START + new URL(link).hash);
      await expect(other.getByRole("heading", { name: "Are these yours?" })).toBeVisible({ timeout: 15_000 });
      await expect(other.locator(".keep-other")).toContainText("This device keeps its own weeks under another code");
      const shown = (await other.locator(".keep-other .keep-code [aria-hidden]").innerText()).replace(/\s/g, "");
      expect(shown).toBe(mine);
      await other.getByRole("button", { name: "No", exact: true }).click();
      // Saying no leaves this device's own keep exactly as it was.
      await other.getByRole("button", { name: "Kept" }).click();
      await other.getByRole("button", { name: "Show the code" }).click();
      expect((await other.locator(".keep-code [aria-hidden]").innerText()).replace(/[\s-]/g, "")).toBe(mine);
    } finally {
      await ctx.close();
    }
  });

  test("a reload while the weeks are still coming down changes nothing on this device, and nothing of its goes", async ({
    page,
    browser,
  }) => {
    await open(page, { invite: true });
    const { link } = await keepFrom(page);
    const { ctx, other } = await otherDevice(page, browser);
    try {
      await open(other, { invite: true });
      await startOwn(other);
      await say(other, "Dentist on 12 Jan");
      await finishStarting(other);
      await savedWhen(other, (r) => r.items.length > 0 && r.step === null);
      await other.goto("about:blank");
      await other.goto(START + new URL(link).hash);
      await expect(other.getByRole("heading", { name: "Are these yours?" })).toBeVisible({ timeout: 15_000 });
      const posts: string[] = [];
      other.on("request", (r) => r.method() === "POST" && posts.push(r.url()));
      await other.route("**/records?since=*", () => {}); // never answered
      await other.getByRole("button", { name: "Yes, open them" }).click();
      await expect(sheet(other)).toContainText("Opening your weeks");
      await other.goto("about:blank");
      await other.unroute("**/records?since=*");
      await other.goto(START);
      await expect.poll(async () => (await pieces(other)).some((l) => l.startsWith("Dentist"))).toBe(true);
      await expect(other.getByRole("button", { name: "Keep these weeks" })).toBeVisible();
      await wake(other);
      await other.waitForTimeout(1500);
      expect(posts).toEqual([]);
    } finally {
      await ctx.close();
    }
  });

  test("opening other weeks while this device’s own keep is still syncing stays opened after a reload", async ({
    page,
    browser,
  }) => {
    await open(page, { invite: true });
    const { link } = await keepFrom(page);
    const { ctx, other } = await otherDevice(page, browser);
    try {
      await open(other, { invite: true });
      await startOwn(other);
      await say(other, "Dentist on 12 Jan");
      await finishStarting(other);
      await other.getByRole("button", { name: "Keep these weeks" }).click();
      await other.getByRole("button", { name: "Keep them" }).click();
      await expect(other.getByRole("heading", { name: "Your weeks are kept" })).toBeVisible({ timeout: 15_000 });
      await other.getByRole("button", { name: "Show the code" }).click();
      const own = (await other.locator(".keep-code [aria-hidden]").innerText()).replace(/[\s-]/g, "");
      // The page opens again with the link, and its own keep's sync is slow to answer.
      let first = true;
      await other.route("**/records?since=*", async (route) => {
        if (first) {
          first = false;
          await new Promise((r) => setTimeout(r, 5000));
        }
        await route.continue().catch(() => {});
      });
      await other.goto("about:blank");
      await other.goto(START + new URL(link).hash);
      await theyAreMine(other);
      await expect
        .poll(async () => (await pieces(other)).some((l) => l.startsWith(MARK)), { timeout: 15_000 })
        .toBe(true);
      await other.waitForTimeout(6000); // the slow answer lands
      await other.reload();
      await wake(other);
      await other.waitForTimeout(2500);
      const now = await pieces(other);
      expect(now.some((l) => l.startsWith(MARK))).toBe(true);
      expect(now.some((l) => l.startsWith("Dentist"))).toBe(false);
      // This device's own keep is whole: another device opens it and finds the dentist, and only that.
      await page.goto("about:blank");
      await page.goto(`${START}#keep=${own}`);
      await theyAreMine(page);
      await expect
        .poll(async () => (await pieces(page)).some((l) => l.startsWith("Dentist")), { timeout: 15_000 })
        .toBe(true);
      expect((await pieces(page)).some((l) => l.startsWith(MARK))).toBe(false);
    } finally {
      await ctx.close();
    }
  });

  test("a damaged link says so, on a device that has never opened Jarvis", async ({ page }) => {
    await page.goto(`${START}#keep=ABCDEFGHJKMNPQRSTVWXYZ0123456789ABCD`);
    await expect(page.getByRole("heading", { name: "That didn’t open" })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole("alert")).toContainText("This link is damaged");
  });

  test("a keep survives a reload on the device that made it, and says so without asking for the code again", async ({
    page,
  }) => {
    await open(page, { invite: true });
    await keepFrom(page);
    await page.getByRole("button", { name: "Done" }).click();
    await page.reload();
    await expect(page.getByRole("heading", { name: "Your weeks" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Kept" })).toBeVisible();
    await page.getByRole("button", { name: "Kept" }).click();
    await expect(page.getByRole("heading", { name: "Your weeks are kept" })).toBeVisible();
  });

  test("offline, changes wait and say so; back online they go", async ({ page, context }) => {
    await open(page, { invite: true });
    await keepFrom(page);
    await page.getByRole("button", { name: "Done" }).click();
    await context.setOffline(true);
    await say(page, "Dentist on 12 Jan");
    await page.getByRole("button", { name: "Kept" }).click();
    await expect(sheet(page)).toContainText(/Offline\. (1 change will go|Changes will go) when you’re back\./, {
      timeout: 15_000,
    });
    await context.setOffline(false);
    await wake(page);
    await expect(sheet(page)).toContainText(/In step, /, { timeout: 20_000 });
  });
});

test.describe("AC10: Delete everything", () => {
  test("it asks first, says what it will take, and “Keep it” changes nothing", async ({ page }) => {
    await open(page, { invite: true });
    await keepFrom(page);
    await page.getByRole("button", { name: "Done" }).click();
    await page.getByRole("button", { name: "What leaves this device" }).click();
    await page.getByRole("button", { name: "Delete everything" }).click();
    const sure = page.getByRole("alertdialog");
    await expect(sure).toContainText("Delete your weeks from this browser and from our server? This can’t be undone.");
    await sure.getByRole("button", { name: "Keep it" }).click();
    await expect(page.getByRole("alertdialog")).toHaveCount(0);
    expect((await stored(page))?.items.length).toBeGreaterThan(0);
  });

  test("it leaves nothing in the browser and nothing on the server, and the page starts fresh", async ({
    page,
    browser,
  }) => {
    const base = serverHolds().records;
    await open(page, { invite: true });
    const { code, link } = await keepFrom(page);
    await expect.poll(() => serverHolds().records).toBeGreaterThan(base);
    await page.getByRole("button", { name: "Done" }).click();

    await deleteEverything(page);

    // Back to the first visit: Meera’s sample, with the weeks gone.
    await expect(page.getByRole("heading", { name: "Meera’s weeks" })).toBeVisible({ timeout: 15_000 });
    expect(new URL(page.url()).pathname).toBe("/");
    // Let the fresh page save its own empty record, then look at everything the browser still holds.
    await page.waitForTimeout(600);
    const kept = await everythingStored(page);
    for (const w of [MARK, "pottery", code, "keep:", "Half marathon", "test"])
      expect(kept, `${w} is still in the browser`).not.toContain(w);
    const rec = await stored(page);
    expect(rec?.items ?? []).toHaveLength(0);
    expect(rec?.sent ?? []).toHaveLength(0);
    expect(rec?.kept).toBeFalsy();
    expect(rec?.invite).toBeUndefined();
    expect(JSON.stringify(await page.evaluate(() => ({ ...localStorage, ...sessionStorage })))).toBe("{}");
    expect(await page.evaluate(async () => (await caches.keys()).length)).toBe(0);

    // The server: its records for this keep are gone, and the code opens nothing.
    await expect.poll(() => serverHolds().records, { timeout: 10_000 }).toBe(base);
    const { ctx, other } = await otherDevice(page, browser);
    try {
      await other.goto(START + new URL(link).hash);
      await expect(other.locator("body")).not.toContainText(MARK, { timeout: 8000 });
      await expect(other.getByRole("alert").or(other.locator(".say-error"))).toContainText(
        /no keep|isn’t here|gone|can’t find|no longer/i,
        {
          timeout: 15_000,
        },
      );
    } finally {
      await ctx.close();
    }
  });

  test("a second device that had the keep is told it is gone, and keeps its own copy of the weeks", async ({
    page,
    browser,
  }) => {
    await open(page, { invite: true });
    const { link } = await keepFrom(page);
    await page.getByRole("button", { name: "Done" }).click();
    const { ctx, other } = await otherDevice(page, browser);
    try {
      await other.goto(START + new URL(link).hash);
      await theyAreMine(other);
      await expect.poll(async () => (await pieces(other)).some((l) => l.startsWith(MARK))).toBe(true);
      await deleteEverything(page);
      await expect(page.getByRole("heading", { name: "Meera’s weeks" })).toBeVisible({ timeout: 15_000 });
      await wake(other);
      // Once the keep is gone the button says what it is again; it is where the person asks.
      await other.getByRole("button", { name: /^(Kept|Keep these weeks)$/ }).click();
      await expect(other.getByRole("heading", { name: "This keep is gone" })).toBeVisible({ timeout: 20_000 });
      // Its own weeks are still on screen: another device’s deletion does not empty this one.
      await other.getByRole("button", { name: "Close" }).click();
      expect((await pieces(other)).some((l) => l.startsWith(MARK))).toBe(true);
    } finally {
      await ctx.close();
    }
  });

  test("offline, a kept copy is not deleted behind the person’s back: it says so and nothing goes", async ({
    page,
    context,
  }) => {
    await open(page, { invite: true });
    await keepFrom(page);
    await page.getByRole("button", { name: "Done" }).click();
    await page.getByRole("button", { name: "What leaves this device" }).click();
    await page.getByRole("button", { name: "Delete everything" }).first().click();
    await context.setOffline(true);
    await page.getByRole("alertdialog").getByRole("button", { name: "Delete everything" }).click();
    await expect(page.getByRole("alertdialog")).toContainText(
      "I couldn’t reach our server, so the kept copy is still there. Nothing was deleted.",
    );
    expect((await stored(page))?.items.length).toBeGreaterThan(0);
    await context.setOffline(false);
  });

  test("with nothing kept it still wipes the browser, and a saved copy is the person’s own way back", async ({
    page,
  }) => {
    await open(page);
    await startOwn(page);
    await say(page, `${MARK} on 6 Feb`);
    await finishStarting(page);
    await savedWhen(page, (r) => r.items.length > 0 && r.step === null);
    await page.getByRole("button", { name: "What leaves this device" }).click();
    await expect(sheet(page)).toContainText("Nothing of yours is kept on our server.");
    await page.getByRole("button", { name: "Delete everything" }).first().click();
    await expect(page.getByRole("alertdialog")).not.toContainText("our server");
    await page.getByRole("alertdialog").getByRole("button", { name: "Delete everything" }).click();
    await expect(page.getByRole("heading", { name: "Meera’s weeks" })).toBeVisible({ timeout: 15_000 });
    await page.waitForTimeout(500);
    expect(await everythingStored(page)).not.toContain(MARK);
  });

  test("a change made an instant before Delete everything does not come back with the next page", async ({ page }) => {
    await open(page);
    await startOwn(page);
    await say(page, `${MARK} on 6 Feb`);
    await finishStarting(page);
    // No pause: the weeks were changed this very moment, so a save is still waiting to happen.
    await page.getByRole("button", { name: "What leaves this device" }).click();
    await page.getByRole("button", { name: "Delete everything" }).first().click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Delete everything" }).click();
    await page.waitForLoadState("load");
    await page.waitForTimeout(1500);
    await expect(page.getByRole("heading", { name: "Meera’s weeks" })).toBeVisible();
    expect(await everythingStored(page)).not.toContain(MARK);
  });

  test("save a copy, delete, then open the copy: the weeks come back from the person’s own file", async ({ page }) => {
    await open(page);
    await startOwn(page);
    await say(page, `${MARK} on 6 Feb`);
    await finishStarting(page);
    await savedWhen(page, (r) => r.items.length > 0 && r.step === null);
    await page.getByRole("button", { name: "What leaves this device" }).click();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Save a copy" }).click();
    const file = await download;
    const path = await file.path();
    expect(file.suggestedFilename()).toBe("jarvis-weeks-2026-12-17.json");
    await page.getByRole("button", { name: "Delete everything" }).first().click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Delete everything" }).click();
    await expect(page.getByRole("heading", { name: "Meera’s weeks" })).toBeVisible({ timeout: 15_000 });
    // Open it again: first the way in is "Start mine", then the weeks sheet.
    await page.goto(START);
    await page.locator("[data-tray=goa]").click();
    await page.locator(`[data-drop="2027-01-16"]`).click();
    await page.getByRole("button", { name: "Start mine" }).click();
    await say(page, "Half marathon on 21 Feb");
    await finishStarting(page);
    await page.getByRole("button", { name: "What leaves this device" }).click();
    await page.locator('input[type=file][accept*=".json"]').setInputFiles(path as string);
    await expect(note(page)).toContainText("Opened your copy.", { timeout: 10_000 });
    await expect.poll(async () => (await pieces(page)).some((l) => l.startsWith(MARK))).toBe(true);
  });

  test("a file that is not a copy of the weeks is refused in words", async ({ page }) => {
    await open(page);
    await startOwn(page);
    await say(page, "Half marathon on 21 Feb");
    await finishStarting(page);
    await page.getByRole("button", { name: "What leaves this device" }).click();
    await page.locator('input[type=file][accept*=".json"]').setInputFiles({
      name: "other.json",
      mimeType: "application/json",
      buffer: Buffer.from('{"hello": "world"}'),
    });
    await expect(note(page)).toContainText("That file isn’t a copy of Jarvis weeks.");
  });
});

test.describe("reload and offline", () => {
  test("the person’s weeks are still there after a reload, and the sample is not saved as theirs", async ({ page }) => {
    await open(page);
    await expect(page.locator("[data-tray=goa]")).toBeVisible();
    await page.reload();
    await expect(page.getByRole("heading", { name: "Meera’s weeks" })).toBeVisible();
    await startOwn(page);
    await say(page, "Half marathon on 21 Feb");
    await finishStarting(page);
    await savedWhen(page, (r) => r.items.length > 0 && r.step === null);
    await page.reload();
    await expect(page.getByRole("heading", { name: "Your weeks" })).toBeVisible();
    await expect(page.getByLabel("Half marathon, Sunday 21 February")).toBeVisible();
    // Coming back opens their weeks at once: no first-visit prompt.
    await expect(page.getByText("Meera wants to go to Goa")).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "What do you want?" })).toHaveCount(0);
  });

  test("a reload part-way through starting returns to the same step", async ({ page }) => {
    await open(page);
    await startOwn(page);
    await savedWhen(page, (r) => r.mode === "own");
    await page.reload();
    await expect(page.getByRole("heading", { name: "What do you want?" })).toBeVisible();
  });

  test("half-typed words are not lost to a panel, and a typed sentence is kept out of storage until it is added", async ({
    page,
  }) => {
    await open(page);
    await startOwn(page);
    await page.locator(".say-input").fill("Something I have not decided to add");
    await page.waitForTimeout(500);
    expect(await everythingStored(page)).not.toContain("not decided");
  });

  test("if the page breaks, “Save a copy” and “Delete everything” are still there", async ({ page }) => {
    await open(page);
    await startOwn(page);
    await say(page, `${MARK} on 6 Feb`);
    await finishStarting(page);
    await savedWhen(page, (r) => r.items.length > 0 && r.step === null);
    // Something the weeks can't draw: a title that isn't words.
    await page.evaluate(
      () =>
        new Promise<void>((resolve, reject) => {
          const req = indexedDB.open("jarvis", 1);
          req.onerror = () => reject(req.error);
          req.onsuccess = () => {
            const tx = req.result.transaction("kv", "readwrite");
            const kv = tx.objectStore("kv");
            const got = kv.get("saved");
            got.onsuccess = () => {
              const rec = got.result;
              rec.items.push({ id: "odd", of: null, title: { x: 1 }, when: { from: "2027-01-09" }, yes: true });
              kv.put(rec, "saved");
            };
            tx.oncomplete = () => {
              req.result.close();
              resolve();
            };
          };
        }),
    );
    page.on("pageerror", () => {});
    await page.reload();
    await expect(page.getByRole("heading", { name: "Something on this page broke" })).toBeVisible({ timeout: 15_000 });
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Save a copy" }).click();
    const file = await download;
    expect(file.suggestedFilename()).toBe("jarvis-weeks-2026-12-17.json");
    const { readFile } = await import("node:fs/promises");
    expect(await readFile((await file.path()) as string, "utf8")).toContain(MARK);
    await page.getByRole("button", { name: "Delete everything" }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Delete everything" }).click();
    await expect(page.getByRole("heading", { name: "Meera’s weeks" })).toBeVisible({ timeout: 15_000 });
    const left = await everythingStored(page);
    expect(left).not.toContain(MARK);
  });

  test("a deleted-everything browser reloads as a first visit", async ({ page }) => {
    await open(page);
    await startOwn(page);
    await say(page, "Half marathon on 21 Feb");
    await finishStarting(page);
    await savedWhen(page, (r) => r.items.length > 0);
    await deleteEverything(page);
    await expect(page.getByRole("heading", { name: "Meera’s weeks" })).toBeVisible({ timeout: 15_000 });
    await page.reload();
    await expect(page.getByRole("heading", { name: "Meera’s weeks" })).toBeVisible();
    expect(await databases(page)).toEqual(expect.arrayContaining(["jarvis"]));
  });

  test.describe("with the service worker", () => {
    test.use({ serviceWorkers: "allow" });

    test("offline, the app opens with the person’s weeks, and typing still works", async ({ page, context }) => {
      await open(page);
      await expect(page.locator("[data-tray=goa]")).toBeVisible();
      await page.evaluate(() => navigator.serviceWorker.ready.then(() => true));
      // One more load, now controlled, so the scripts are in the cache.
      await page.reload();
      await expect.poll(() => page.evaluate(() => navigator.serviceWorker.controller !== null)).toBe(true);
      await page.reload();
      await startOwn(page);
      await say(page, "Half marathon on 21 Feb");
      await finishStarting(page);
      await savedWhen(page, (r) => r.items.length > 0 && r.step === null);

      await context.setOffline(true);
      await page.goto("/");
      await expect(page.getByRole("heading", { name: "Your weeks" })).toBeVisible({ timeout: 15_000 });
      await expect(page.getByLabel(/^Half marathon, Sunday 21 February/)).toBeVisible();
      // Reading a sentence is on the device, so it still works with no network.
      await say(page, "Dentist on 12 Jan");
      await expect(page.getByLabel(/^Dentist, Tuesday 12 January/)).toBeVisible();
      await savedWhen(page, (r) => r.items.some((i) => i.title === "Dentist"));
      await page.reload();
      await expect(page.getByLabel(/^Dentist, Tuesday 12 January/)).toBeVisible();
      await context.setOffline(false);
    });

    test("offline, asking Claude fails in words and nothing is lost", async ({ page, context }) => {
      await open(page, { invite: true, config: { claude: true } });
      await startOwn(page);
      await say(page, "Thinking of guitar lessons with Ravi Menon in Indiranagar, ₹4500 a month, call 98450 12345");
      await context.setOffline(true);
      await page.getByRole("button", { name: "Ask Claude" }).click();
      await expect(page.getByRole("alert")).toContainText("Claude didn’t answer. Nothing was kept.");
      await expect(page.getByRole("button", { name: "Place it myself" })).toBeVisible();
      await context.setOffline(false);
    });
  });

  test("the first screen never waits on the network: slow config does not hide the weeks", async ({ page }) => {
    await page.route("**/api/config", async (r) => {
      await new Promise((res) => setTimeout(res, 4000));
      await r.fulfill({ json: { google: null, claude: false } });
    });
    await page.goto(START);
    await expect(page.locator("[data-tray=goa]")).toBeVisible({ timeout: 3000 });
  });
});
