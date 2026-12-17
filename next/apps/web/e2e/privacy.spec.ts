// AC7: a sentence that goes to Claude leaves with amounts, names and numbers hidden, and the person sees the
// exact copy before anything is sent. /api/read is answered by the test, so nothing reaches Claude.
import { expect, type Page, type Route, test } from "@playwright/test";
import { lastInvite, open, savedWhen, say, sayBox, startOwn, watch } from "./support.ts";

/** A sentence the device cannot read, full of private details. All of them are invented. */
const SENTENCE = "Thinking of guitar lessons with Ravi Menon in Indiranagar, ₹4500 a month, call 98450 12345";
const SECRETS = ["Ravi", "Menon", "Indiranagar", "4500", "98450", "12345"];

interface Wire {
  code: string;
  today: string;
  text: string;
  wants: { id: string; title: string }[];
}

/** Answers like Claude would: one item, using only the tokens it was sent. */
function claudeAnswer(req: Wire) {
  const tokens = req.text.match(/\[\[[A-Z]+\d+\]\]/g) ?? [];
  const name = tokens.find((t) => t.includes("NAME"));
  const amount = tokens.find((t) => t.includes("AMT"));
  return {
    items: [
      {
        title: `Guitar lessons${name ? ` with ${name}` : ""}`,
        of: null,
        span: { from: "2027-01-20", to: null },
        weekly: null,
        monthly: null,
        vague: false,
        hours: 1,
        flexible: false,
        settled: false,
        amount: amount ?? null,
        direction: amount ? "out" : null,
        have: false,
        everyday: false,
      },
    ],
  };
}

async function claudeOn(page: Page, handler?: (route: Route, req: Wire) => Promise<void> | void) {
  const sent: Wire[] = [];
  await page.route("**/api/read", async (route) => {
    const req = JSON.parse(route.request().postData() ?? "{}") as Wire;
    sent.push(req);
    if (handler) return handler(route, req);
    return route.fulfill({ json: claudeAnswer(req) });
  });
  return sent;
}

test.describe("AC7: what leaves, and the copy that shows it", () => {
  test("nothing is sent until “Ask Claude”, and the copy hides every private detail", async ({ page }) => {
    const sent = await claudeOn(page);
    const net = watch(page);
    await open(page, { invite: true, config: { claude: true } });
    await startOwn(page);
    net.clear();

    await say(page, SENTENCE);
    const copy = page.locator(".say-copy");
    await expect(copy).toContainText("Claude can help. This is all it would see, with today’s date:");
    // The date goes too, and it is said in the copy.
    await expect(copy).toContainText("With it go today’s date, Thu 17 Dec");
    // The screen already shows the covered words, and nothing has been sent.
    for (const s of SECRETS) await expect(copy).not.toContainText(s);
    expect(sent).toHaveLength(0);
    expect(net.api().filter((s) => s.url.pathname === "/api/read")).toHaveLength(0);

    await copy.getByRole("button", { name: "Show the exact copy" }).click();
    const [date, exact] = (await page.locator(".say-raw").innerText()).split("\n");
    expect(date).toBe("today: 2026-12-17");
    expect(exact).toBe("Thinking of guitar lessons with [[NAME1]] in [[PLACE1]], [[AMT1]] a month, call [[CONTACT1]]");

    await copy.getByRole("button", { name: "Ask Claude" }).click();
    await expect.poll(() => sent.length).toBe(1);
    // What left is the copy that was shown, word for word.
    expect(sent[0]?.text).toBe(exact);
    expect(sent[0]?.today).toBe("2026-12-17");
    const wire = JSON.stringify(sent[0]);
    for (const s of SECRETS) expect(wire).not.toContain(s);
    expect(sent[0]?.code).toBe(lastInvite());
    // Nothing else went out beside the sentence: no cookies, nothing about the weeks but their covered names.
    const post = net.api().find((s) => s.url.pathname === "/api/read");
    expect(post?.headers.cookie).toBeUndefined();
  });

  test("the reply’s tokens are filled back in on the device, so the person sees their own words", async ({ page }) => {
    await claudeOn(page);
    await open(page, { invite: true, config: { claude: true } });
    await startOwn(page);
    await say(page, SENTENCE);
    await page.getByRole("button", { name: "Ask Claude" }).click();
    // The title came back as "Guitar lessons with [[NAME1]]"; the screen has the real name.
    await expect(page.getByLabel(/^Guitar lessons with Ravi Menon, /).first()).toBeVisible();
    await expect(page.locator("body")).not.toContainText("[[");
    const rec = await savedWhen(page, (r) => r.items.some((i) => i.title.startsWith("Guitar")));
    const item = rec?.items.find((i) => i.title.startsWith("Guitar lessons"));
    expect(item?.title).toBe("Guitar lessons with Ravi Menon");
    expect(item?.amount).toBe(-4500);
  });

  test("the person can cover another word before sending, and it is covered in what leaves", async ({ page }) => {
    const sent = await claudeOn(page);
    await open(page, { invite: true, config: { claude: true } });
    await startOwn(page);
    await say(page, SENTENCE);
    await page.getByRole("button", { name: /^guitar\. Tap to cover\./ }).click();
    await expect(page.getByRole("button", { name: /^guitar, covered as covered\. Tap to uncover\./ })).toBeVisible();
    await page.getByRole("button", { name: "Ask Claude" }).click();
    await expect.poll(() => sent.length).toBe(1);
    expect(sent[0]?.text).not.toMatch(/guitar/i);
    expect(sent[0]?.text).toContain("[[HIDDEN1]]");
  });

  test("amounts, numbers and contacts stay covered whatever is tapped", async ({ page }) => {
    const sent = await claudeOn(page);
    await open(page, { invite: true, config: { claude: true } });
    await startOwn(page);
    await say(page, SENTENCE);
    const amount = page.getByRole("button", { name: /covered as amount\. Always covered\./ });
    await expect(amount).toHaveAttribute("aria-disabled", "true");
    await amount.click({ force: true });
    await expect(amount).toHaveAttribute("aria-pressed", "true");
    const contact = page.getByRole("button", { name: /covered as contact\. Always covered\./ });
    await contact.click({ force: true });
    await page.getByRole("button", { name: "Ask Claude" }).click();
    await expect.poll(() => sent.length).toBe(1);
    expect(JSON.stringify(sent[0])).not.toMatch(/4500|98450|12345/);
  });

  test("a name the person uncovers is the person’s choice, and it is the one thing that then shows", async ({
    page,
  }) => {
    const sent = await claudeOn(page);
    await open(page, { invite: true, config: { claude: true } });
    await startOwn(page);
    await say(page, SENTENCE);
    await page
      .getByRole("button", {
        name: /^Ravi Menon, covered as name\. Tap to uncover\.|covered as name\. Tap to uncover\./,
      })
      .first()
      .click();
    await page.getByRole("button", { name: "Ask Claude" }).click();
    await expect.poll(() => sent.length).toBe(1);
    expect(sent[0]?.text).toContain("Ravi");
    expect(sent[0]?.text).not.toMatch(/4500|98450|12345/);
  });

  test("“What leaves this device” lists the sentence as it left, and holds no real value", async ({ page }) => {
    await claudeOn(page);
    await open(page, { invite: true, config: { claude: true } });
    await startOwn(page);
    await say(page, SENTENCE);
    await page.getByRole("button", { name: "Ask Claude" }).click();
    await expect(page.getByLabel(/^Guitar lessons with Ravi Menon, /).first()).toBeVisible();
    await page.getByRole("button", { name: "What leaves this device" }).click();
    const leaves = page.locator(".ws-sheet");
    await expect(leaves).toContainText("One sentence left for Claude, covered as you saw it.");
    await leaves.getByRole("button", { name: "See exactly what" }).click();
    await expect(leaves.locator(".sent-text")).toContainText("Thinking of guitar lessons with name in place");
    for (const s of SECRETS) await expect(leaves.locator(".sent")).not.toContainText(s);
    // And the record on this device keeps the copy, not the values.
    const rec = await savedWhen(page, (r) => r.sent.length > 0);
    expect(JSON.stringify(rec?.sent)).not.toMatch(/Ravi|Menon|Indiranagar|4500|98450/);
    expect(rec?.sent).toHaveLength(1);
  });

  test("the log shows the names of wants that went along covered the way the sentence is, and the date", async ({
    page,
  }) => {
    const sent = await claudeOn(page);
    await open(page, { invite: true, config: { claude: true } });
    await startOwn(page);
    await say(page, "Coffee with Ravi Menon on 9 Jan");
    await say(page, SENTENCE);
    // Before sending: the names of wants that go along, covered, and never as raw placeholders.
    const copy = page.locator(".say-copy");
    await expect(copy.locator(".say-with")).toContainText("and the names of things you want: Coffee with name");
    await page.getByRole("button", { name: "Ask Claude" }).click();
    await expect.poll(() => sent.length).toBe(1);
    expect(sent[0]?.wants.map((w) => w.title)).toContain("Coffee with [[NAME1]]");
    await page.getByRole("button", { name: "What leaves this device" }).click();
    const leaves = page.locator(".ws-sheet");
    await leaves.getByRole("button", { name: "See exactly what" }).click();
    await expect(leaves.locator(".sent")).toContainText("With the date, Thu 17 Dec, and the names of your wants:");
    await expect(leaves.locator(".sent")).toContainText("Coffee with name");
    await expect(leaves.locator(".sent")).not.toContainText("[[");
    await expect(leaves.locator(".sent")).not.toContainText("Ravi");
  });

  test("a sentence the device can read never goes to Claude, with Claude switched on", async ({ page }) => {
    const sent = await claudeOn(page);
    await open(page, { invite: true, config: { claude: true } });
    await startOwn(page);
    await say(page, "Half marathon on 21 Feb for ₹1500");
    await expect(page.getByLabel("Half marathon, Sunday 21 February")).toBeVisible();
    expect(sent).toHaveLength(0);
    await page.getByRole("button", { name: "What leaves this device" }).click();
    await expect(page.getByText("Nothing you typed has gone to Claude.")).toBeVisible();
  });

  // When Claude can't be asked, a copy that can't be sent is never shown: the words go in, ready to place by hand.
  test("without an invite link Claude is not asked, and the words go in by hand", async ({ page }) => {
    const sent = await claudeOn(page);
    await open(page, { config: { claude: true } });
    await startOwn(page);
    await say(page, SENTENCE);
    await expect(page.locator(".say-copy")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Ask Claude" })).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "I couldn’t place that. Put it on a day yourself?" })).toBeVisible();
    await expect(page.getByLabel("Name")).toHaveValue(/^Thinking of guitar lessons/);
    expect(sent).toHaveLength(0);
  });

  test("when Claude is not switched on, nothing is shown that can’t be sent, and nothing is sent", async ({ page }) => {
    const sent = await claudeOn(page);
    await open(page, { invite: true });
    await startOwn(page);
    await say(page, SENTENCE);
    await expect(page.locator(".say-copy")).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "I couldn’t place that. Put it on a day yourself?" })).toBeVisible();
    // The weeks are open to tap: a day placed by hand puts it there.
    await page.getByRole("button", { name: /^Wednesday 20 January/ }).click();
    await expect(page.getByLabel(/^Thinking of guitar lessons/).first()).toBeVisible();
    expect(sent).toHaveLength(0);
  });

  for (const [status, words] of [
    [401, "That invite didn’t work, so nothing was sent."],
    [429, "That’s all the asking for today."],
    [503, "Claude didn’t answer. Nothing was kept."],
  ] as const) {
    test(`a ${status} from the server is said in plain words and nothing is added`, async ({ page }) => {
      await claudeOn(page, (route) => route.fulfill({ status, json: { error: status === 401 ? "code" : "x" } }));
      await open(page, { invite: true, config: { claude: true } });
      await startOwn(page);
      await say(page, SENTENCE);
      await page.getByRole("button", { name: "Ask Claude" }).click();
      await expect(page.getByRole("alert")).toContainText(words);
      await page.waitForTimeout(500);
      const rec = await savedWhen(page);
      expect(rec?.items ?? []).toHaveLength(0);
      // The words are still there to change, and the person can still place it by hand.
      await expect(page.getByRole("button", { name: "Place it myself" })).toBeVisible();
    });
  }

  test("a send that gets no answer is still listed as having left, with what came of it", async ({ page }) => {
    await claudeOn(page, (route) => route.fulfill({ status: 503, json: { error: "unavailable" } }));
    await open(page, { invite: true, config: { claude: true } });
    await startOwn(page);
    await say(page, SENTENCE);
    await page.getByRole("button", { name: "Ask Claude" }).click();
    await expect(page.getByRole("alert")).toContainText("Claude didn’t answer.");
    await page.getByRole("button", { name: "Change the words" }).click();
    await page.getByRole("button", { name: "What leaves this device" }).click();
    const leaves = page.locator(".ws-sheet");
    await expect(leaves).toContainText("One sentence left for Claude, covered as you saw it.");
    await leaves.getByRole("button", { name: "See exactly what" }).click();
    await expect(leaves).toContainText("No answer came back.");
    for (const s of SECRETS) await expect(leaves.locator(".sent")).not.toContainText(s);
    const rec = await savedWhen(page, (r) => r.sent.length > 0);
    expect(rec?.sent).toHaveLength(1);
  });

  test("an answer Claude read but that wasn’t used is listed as such", async ({ page }) => {
    await claudeOn(page, (route) => route.fulfill({ status: 502, json: { error: "unreadable" } }));
    await open(page, { invite: true, config: { claude: true } });
    await startOwn(page);
    await say(page, SENTENCE);
    await page.getByRole("button", { name: "Ask Claude" }).click();
    await expect(page.getByRole("alert")).toContainText("didn’t make sense");
    await page.getByRole("button", { name: "Change the words" }).click();
    await page.getByRole("button", { name: "What leaves this device" }).click();
    await page.locator(".ws-sheet").getByRole("button", { name: "See exactly what" }).click();
    await expect(page.locator(".ws-sheet")).toContainText("Claude answered, but I didn’t use it.");
  });

  test("an answer that breaks the promised shape is thrown away, not used", async ({ page }) => {
    await claudeOn(page, (route) => route.fulfill({ json: { items: [{ title: "Ravi’s number is 98450 12345" }] } }));
    await open(page, { invite: true, config: { claude: true } });
    await startOwn(page);
    await say(page, SENTENCE);
    await page.getByRole("button", { name: "Ask Claude" }).click();
    await expect(page.getByRole("alert")).toContainText("Claude’s answer didn’t make sense, so I didn’t use it.");
    await page.waitForTimeout(500);
    expect((await savedWhen(page))?.items ?? []).toHaveLength(0);
  });

  test("an answer that invents a private token is refused", async ({ page }) => {
    await claudeOn(page, (route, req) => {
      const answer = claudeAnswer(req);
      (answer.items[0] as { title: string }).title = "Lessons with [[NAME9]]";
      return route.fulfill({ json: answer });
    });
    await open(page, { invite: true, config: { claude: true } });
    await startOwn(page);
    await say(page, SENTENCE);
    await page.getByRole("button", { name: "Ask Claude" }).click();
    await expect(page.getByRole("alert")).toContainText("didn’t make sense");
  });

  test("Escape leaves the copy and goes back to the words, which are still there", async ({ page }) => {
    await open(page, { invite: true, config: { claude: true } });
    await startOwn(page);
    await say(page, SENTENCE);
    await expect(page.locator(".say-copy")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.locator(".say-copy")).toHaveCount(0);
    await expect(sayBox(page)).toHaveValue(SENTENCE);
  });

  test("the page can talk only to our server and Google: any other address is blocked by the browser", async ({
    page,
  }) => {
    await open(page);
    const blocked = await page.evaluate(async () => {
      try {
        await fetch("https://example.org/ping", { mode: "no-cors" });
        return false;
      } catch {
        return true;
      }
    });
    expect(blocked).toBe(true);
    const header = await page.request.get("/");
    const csp = header.headers()["content-security-policy"] ?? "";
    // Only the three Google addresses the app reads from, not the whole of either host.
    expect(csp).toContain(
      "connect-src 'self' https://www.googleapis.com/calendar/v3/calendars/primary/events https://gmail.googleapis.com/gmail/v1/users/me/messages https://gmail.googleapis.com/gmail/v1/users/me/messages/;",
    );
    expect(csp).toContain("default-src 'none'");
    expect(header.headers()["referrer-policy"]).toBe("no-referrer");
  });
});
