// AC2, AC3 and AC5 on the person's own weeks: typing a dated want, a rhythm and an event; vague dates; yes, no
// and undo on something typed; money asked for only when the yes has a price.
import { expect, type Page, test } from "@playwright/test";
import {
  finishStarting,
  headline,
  isPhone,
  no,
  open,
  pieces,
  savedWhen,
  say,
  sayBox,
  sheet,
  startOwn,
  tapOn,
  yes,
} from "./support.ts";

test.beforeEach(async ({ page }) => {
  await open(page);
  await startOwn(page);
});

const note = (page: Page) => page.locator(".top-note");

test.describe("AC2: three kinds of thing go into the weeks", () => {
  test("a dated want, a rhythm and a dated event each land in the weeks", async ({ page }) => {
    await say(page, "Half marathon on 21 Feb");
    await expect(page.getByLabel("Half marathon, Sunday 21 February")).toBeVisible();

    await page.getByRole("button", { name: "Say it" }).click();
    await say(page, "Long runs on Saturdays");
    // A rhythm is many blocks, one a week.
    await expect
      .poll(async () => (await pieces(page)).filter((l) => /^Long runs?, Saturday/.test(l)).length)
      .toBeGreaterThan(6);

    await say(page, "Dad’s birthday dinner on 3 Jan");
    await expect(page.getByLabel(/^Dad’s birthday dinner, Sunday 3 January/)).toBeVisible();

    const rec = await savedWhen(page, (r) => r.items.some((i) => /birthday/i.test(i.title)));
    expect(rec?.mode).toBe("own");
    const titles = rec?.items.map((i) => i.title.toLowerCase()) ?? [];
    expect(titles.some((t) => t.includes("half marathon"))).toBe(true);
    expect(titles.some((t) => t.includes("long run"))).toBe(true);
    expect(titles.some((t) => t.includes("birthday dinner"))).toBe(true);
  });

  test("what the device read is shown before it is added, and says nothing left", async ({ page }) => {
    await sayBox(page).fill("Half marathon on 21 Feb, long runs on Saturdays");
    const read = page.locator(".say-read");
    await expect(read).toContainText("Half marathon");
    await expect(read).toContainText("Long runs");
    await expect(read).toContainText("Read on this device. Nothing has left it.");
  });

  test("a vague date gets “When?” and a tap on a day places it", async ({ page }) => {
    await say(page, "Trip to Goa sometime in March");
    await expect(page.getByRole("heading", { name: "When?" })).toBeVisible();
    await expect(sheet(page)).toContainText("Tap a day in your weeks.");
    // Pick a weekend day on the real weeks.
    await page.getByRole("button", { name: /^Saturday 6 February/ }).click();
    await expect(page.getByRole("heading", { name: "When?" })).toHaveCount(0);
    await expect.poll(async () => (await pieces(page)).some((l) => l.startsWith("Trip to Goa"))).toBe(true);
  });

  test("a vague date can be answered with a date further out than the weeks on screen", async ({ page }) => {
    await say(page, "Trip to Goa sometime in March");
    await sheet(page).getByLabel("Or a date further out").fill("2027-03-13");
    await expect(page.getByRole("heading", { name: "When?" })).toHaveCount(0);
    const rec = await savedWhen(page, (r) => r.items.some((i) => /goa/i.test(i.title) && i.when != null));
    const goa = rec?.items.find((i) => i.title.toLowerCase().includes("goa"));
    expect(JSON.stringify(goa?.when)).toContain("2027-03-13");
  });

  test("“Not sure yet” leaves it waiting, in its own words, and says so", async ({ page }) => {
    await say(page, "Dentist next month");
    await expect(page.getByRole("heading", { name: "When?" })).toBeVisible();
    await sheet(page).getByRole("button", { name: "Not sure yet" }).click();
    await expect(note(page)).toContainText("waits for a day");
    await finishStarting(page);
    await expect(sheet(page)).toContainText("Not on a day yet");
    await expect(sheet(page).getByRole("button", { name: "Dentist" })).toBeVisible();
  });

  test("a maybe with a vague date is not promised a question it never gets", async ({ page }) => {
    await sayBox(page).fill("Maybe a trip to Goa sometime in March");
    const promised = /When\? I’ll ask/.test(await page.locator(".say-read").innerText());
    await sayBox(page).press("Enter");
    // The preview either does not promise a question, or the question comes.
    if (promised) await expect(page.getByRole("heading", { name: "When?" })).toBeVisible();
  });

  test("nothing the person types is read as a place to be free", async ({ page }) => {
    await say(page, "Half marathon on 21 Feb");
    await expect(page.locator("body")).not.toContainText(/\bfree\b/i);
  });
});

test.describe("AC3: a typed yes shows what it takes; Yes, No and undo", () => {
  test.beforeEach(async ({ page }) => {
    await say(page, "Half marathon on 21 Feb, long runs on Saturdays");
    await finishStarting(page);
    await say(page, "Maybe a trip to the hills 16 Jan to 17 Jan");
  });

  test("a maybe is tried on its own days at once, and the long run says where it goes", async ({ page }) => {
    await expect(headline(page)).toContainText("Long run");
    await expect(page.locator(".wk-moved").first()).toBeVisible();
    await expect(yes(page)).toContainText("Yes");
  });

  test("Yes keeps it, and Undo puts it back as a maybe", async ({ page }) => {
    const before = await pieces(page);
    await yes(page).click();
    await expect(note(page)).toContainText("is on");
    await expect(page.locator("[data-tray]")).toHaveCount(0);
    await note(page).getByRole("button", { name: "Undo" }).click();
    await expect(note(page)).toContainText("Undone");
    await expect(page.locator("[data-tray]")).toHaveCount(1);
    expect((await pieces(page)).length).toBeLessThanOrEqual(before.length);
  });

  test("No leaves the maybe in the tray and moves nothing", async ({ page }) => {
    await no(page).click();
    await expect(page.locator("[data-tray]")).toHaveCount(1);
    await expect(page.locator(".wk-moved")).toHaveCount(0);
    expect((await pieces(page)).some((l) => /moved from/.test(l))).toBe(false);
  });

  test("Ctrl+Z undoes the last change, and undo can be pressed again to go further back", async ({ page }, info) => {
    test.skip(isPhone(info), "a keyboard shortcut");
    await yes(page).click();
    await expect(note(page)).toContainText("is on");
    await page.locator("body").click({ position: { x: 2, y: 2 } });
    await page.keyboard.press("Control+z");
    await expect(note(page)).toContainText("Undone");
    await page.keyboard.press("Control+z");
    await page.keyboard.press("Control+z");
    await expect(note(page)).toContainText("Undone");
  });
});

test.describe("AC5: money only when the yes has a price", () => {
  test("a yes with no price shows no money line and asks for no figure", async ({ page }) => {
    await say(page, "Maybe hiking on 6 Feb to 7 Feb");
    await expect(headline(page)).toContainText("It fits.");
    await expect(page.locator(".money-ask")).toHaveCount(0);
    await expect(sheet(page)).not.toContainText(/money|bank|₹|rupee/i);
  });

  test("a priced yes admits what it can’t see, and asks for the one figure it lacks", async ({ page }) => {
    await say(page, "Maybe a trip to the hills 22 Jan to 24 Jan, 30k");
    await expect(sheet(page)).toContainText(/I can’t see \w+’s money yet\./);
    const ask = page.locator(".money-ask");
    await expect(ask.getByRole("heading", { name: "What’s in the bank today?" })).toBeVisible();
    await expect(ask).toContainText("It stays on this device.");
    // It never guesses a balance: nothing says "left" until the bank, the pay and the usual week are known.
    await expect(sheet(page)).not.toContainText(/\bleft\b/);
  });

  test("answering the three questions turns “can’t see” into what is left, one at a time", async ({ page }) => {
    await say(page, "Maybe a trip to the hills 22 Jan to 24 Jan, 30k");
    const ask = page.locator(".money-ask");
    await ask.getByLabel("Today, roughly").fill("52k");
    await ask.getByRole("button", { name: "Use it" }).click();
    await expect(ask.getByRole("heading", { name: "When are you next paid, and how much?" })).toBeVisible();
    await ask.getByLabel("Next pay day").fill("2027-01-31");
    await ask.getByLabel("How much").fill("90k");
    await ask.getByRole("button", { name: "Use it" }).click();
    await expect(ask.getByRole("heading", { name: "What does a usual week cost you?" })).toBeVisible();
    await ask.getByLabel("Food, travel, small things").fill("3k to 5k");
    await ask.getByRole("button", { name: "Use it" }).click();
    await expect(page.locator(".money-ask")).toHaveCount(0);
    await expect(sheet(page)).not.toContainText("I can’t see");
    await expect(sheet(page).locator(".try-money")).toBeVisible();
    // What it rests on stays on the device.
    const rec = await savedWhen(page, (r) => r.items.some((i) => i.have));
    expect(rec?.items.some((i) => i.have && i.amount === 52000)).toBe(true);
    expect(rec?.items.every((i) => i.basis)).toBe(true);
  });

  test("“Not now” skips a figure and the try still works", async ({ page }) => {
    await say(page, "Maybe a trip to the hills 22 Jan to 24 Jan, 30k");
    await page.locator(".money-ask").getByRole("button", { name: "Not now" }).click();
    await expect(yes(page)).toBeVisible();
    await yes(page).click();
    await expect(note(page)).toContainText("is on");
  });

  test("a figure that can’t be read is refused in words, and nothing is kept", async ({ page }) => {
    await say(page, "Maybe a trip to the hills 22 Jan to 24 Jan, 30k");
    const ask = page.locator(".money-ask");
    await ask.getByLabel("Today, roughly").fill("plenty");
    await ask.getByRole("button", { name: "Use it" }).click();
    await expect(ask.getByRole("alert")).toContainText("I couldn’t read that amount.");
    const rec = await savedWhen(page, (r) => r.items.length > 0);
    expect(rec?.items.some((i) => i.have)).toBe(false);
  });

  test("a price is read in the person’s currency, and money is not a block in the weeks", async ({ page }) => {
    await say(page, "Maybe a trip to the hills 22 Jan to 24 Jan, 30k");
    await expect.poll(async () => (await pieces(page)).some((l) => /^Trip to the hills/.test(l))).toBe(true);
    const rec = await savedWhen(page, (r) => r.items.some((i) => /hills/i.test(i.title)));
    const trip = rec?.items.find((i) => i.title.toLowerCase().includes("hills"));
    expect(trip?.amount).toBe(-30000);
  });

  test("a priced maybe can be tried again on another weekend after No", async ({ page }) => {
    await say(page, "Half marathon on 21 Feb");
    await finishStarting(page);
    await say(page, "Maybe a trip to the hills 22 Jan to 24 Jan, 30k");
    await page.locator(".money-ask").getByRole("button", { name: "Not now" }).click();
    await no(page).click();
    const id = (await page.locator("[data-tray]").first().getAttribute("data-tray")) as string;
    await tapOn(page, id, "2027-02-06");
    await expect(headline(page)).toBeVisible();
    await expect(yes(page)).toBeVisible();
  });
});

test.describe("money a person can see and correct, only when it matters", () => {
  /** The trip, the bank and the pay, with no usual week: the line then says its figure. */
  async function tripWithMoney(page: Page) {
    await say(page, "Maybe a trip to the hills 22 Jan to 24 Jan, 30k");
    const ask = page.locator(".money-ask");
    await ask.getByLabel("Today, roughly").fill("52k");
    await ask.getByRole("button", { name: "Use it" }).click();
    await ask.getByLabel("Next pay day").fill("2027-01-31");
    await ask.getByLabel("How much").fill("90k");
    await ask.getByRole("button", { name: "Use it" }).click();
    await expect(ask.getByRole("heading", { name: "What does a usual week cost you?" })).toBeVisible();
  }
  const rupees = (s: string) => Number(s.replace(/[^\d]/g, ""));

  test("“how it adds up” lists exactly what was counted, where each came from, and a sum that is the line", async ({
    page,
  }) => {
    await tripWithMoney(page);
    const line = sheet(page).locator(".try-money");
    await expect(line).toContainText("₹22,000 left in");
    await line.click();
    const parts = sheet(page).locator(".sum-part");
    await expect(parts).toHaveCount(2);
    await expect(parts.nth(0)).toContainText("In the bank");
    await expect(parts.nth(0)).toContainText("Your answer, 17 Dec");
    await expect(parts.nth(1)).toContainText("Trip to the hills");
    await expect(parts.nth(1)).toContainText("This yes, paid 17 Dec");
    // The parts add up to the figure on the line, to the rupee.
    const effects = await sheet(page).locator(".sum-effect").allInnerTexts();
    const total = effects.reduce((t, e) => t + (e.startsWith("−") ? -rupees(e) : rupees(e)), 0);
    expect(total).toBe(22000);
    await expect(sheet(page).locator(".sum-figure")).toHaveText("₹22,000");
  });

  test("a figure changed in “how it adds up” changes the line at once, and can be undone", async ({ page }) => {
    await tripWithMoney(page);
    await sheet(page).locator(".try-money").click();
    await sheet(page).locator(".sum-part").filter({ hasText: "In the bank" }).click();
    await sheet(page).getByLabel("Amount").fill("40k");
    await sheet(page).getByRole("button", { name: "Use it" }).first().click();
    await expect(sheet(page).locator(".try-money")).toContainText("₹10,000 left in");
    await expect(sheet(page).locator(".sum-figure")).toHaveText("₹10,000");
    await expect(note(page)).toContainText("Changed in the bank.");
    const rec = await savedWhen(page, (r) => r.items.some((i) => i.have && i.amount === 40000));
    expect(rec?.items.some((i) => i.have && i.amount === 52000)).toBe(false);
    await note(page).getByRole("button", { name: "Undo" }).click();
    await expect(sheet(page).locator(".try-money")).toContainText("₹22,000 left in");
  });

  test("a part can be removed from what is counted, and the line follows", async ({ page }) => {
    await say(page, "Rent 5k on the 1st");
    await tripWithMoney(page);
    await expect(sheet(page).locator(".try-money")).toContainText("₹17,000 left in");
    await sheet(page).locator(".try-money").click();
    await sheet(page).locator(".sum-part").filter({ hasText: "Rent" }).first().click();
    await sheet(page).getByRole("button", { name: "Remove rent" }).click();
    await expect(sheet(page).locator(".sum-part").filter({ hasText: "Rent" })).toHaveCount(0);
    await expect(sheet(page).locator(".try-money")).toContainText("₹22,000 left in");
  });

  test("opening a week shows bills and pay on their days, quietly, and a tap changes one", async ({ page }) => {
    await say(page, "Rent 25k on the 1st");
    await finishStarting(page);
    // Money is not a block in the weeks.
    expect((await pieces(page)).some((l) => /^Rent/.test(l))).toBe(false);
    await page.getByRole("button", { name: "Week of 28 Dec" }).click();
    const rent = page.locator(".wk-money").filter({ hasText: "Rent" });
    await expect(rent).toHaveText("Rent −₹25,000");
    await expect(rent).toHaveAttribute("aria-label", "Rent, ₹25,000 going out, Friday 1 January");
    await rent.click();
    await sheet(page).getByLabel("Amount").fill("26k");
    await sheet(page).getByLabel("Amount").press("Enter");
    await expect(note(page)).toContainText("Changed Rent.");
    await sheet(page).getByRole("button", { name: "Done" }).click();
    // The week stays open behind the sheet; open it again only if it closed.
    const after = page.locator(".wk-money").filter({ hasText: "Rent" });
    if (!(await after.isVisible())) await page.getByRole("button", { name: "Week of 28 Dec" }).click();
    await expect(after).toHaveText("Rent −₹26,000");
  });
});

test.describe("a crowded weekend stays readable", () => {
  test("three things on one weekend each keep a readable line, a Sat–Mon plan reads as one, and the clash says what is missed", async ({
    page,
  }) => {
    await say(page, "bros wedding jaipur 6-8 feb");
    await say(page, "marathon training sundays till 21 feb");
    await say(page, "maybe trip to coorg 6-7 feb");
    await expect(headline(page)).toHaveText("You’d miss Bros wedding Jaipur and one Marathon training.");
    const row = page.locator('.wk-row[data-sat="2027-02-06"]');
    const boxes = row.locator("[data-piece]");
    await expect(boxes).toHaveCount(3);
    // Once they have grown in, each is at least a line of type tall.
    await expect
      .poll(async () =>
        Math.min(...(await boxes.evaluateAll((els) => els.map((e) => e.getBoundingClientRect().height)))),
      )
      .toBeGreaterThanOrEqual(17);
    // The wedding runs on past Sunday, and is taken up again on Monday the 8th.
    await expect(row.locator(".wk-open-end")).toHaveCount(1);
    await expect(page.locator(".wk-open-start")).toHaveCount(1);
  });
});

test.describe("nothing typed vanishes, and what was understood is said", () => {
  test("a price with no day stays in sight while “What else is coming?” asks", async ({ page }) => {
    await say(page, "New coffee machine 1.4 lakh");
    await expect(page.getByRole("heading", { name: "What else is coming?" })).toBeVisible();
    const machine = page.locator("[data-tray]").filter({ hasText: "New coffee machine" });
    await expect(machine).toBeVisible();
    await expect(machine).toContainText("₹1,40,000");
    await say(page, "Maybe a trip to Coorg");
    // A maybe with no day waits beside it, still under the same question.
    await expect(page.getByRole("heading", { name: "What else is coming?" })).toBeVisible();
    await expect(page.locator("[data-tray]").filter({ hasText: "Trip to Coorg" })).toBeVisible();
    await expect(machine).toBeVisible();
  });

  test("the top line says what was understood, with the day", async ({ page }) => {
    await say(page, "frnd wedding in kochi 23 jan");
    // A place it knows is written the way it is spelt; every other word stays as typed.
    await expect(note(page)).toContainText("Friend wedding in Kochi, Sat 23 Jan.");
  });

  test("a price with no day waits in the tray with its price, and a tap says what the money says", async ({ page }) => {
    await say(page, "Scooter 95k");
    await expect(note(page)).toContainText("Scooter, ₹95,000.");
    await finishStarting(page);
    const block = page.locator("[data-tray]").filter({ hasText: "Scooter" });
    await expect(block).toContainText("₹95,000");
    await block.click();
    await expect(headline(page)).toContainText("I can’t see December’s money yet.");
    await expect(page.locator(".money-ask").getByRole("heading", { name: "What’s in the bank today?" })).toBeVisible();
    await yes(page).click();
    // Bought: no longer weighed, and still in sight with its price.
    await expect(page.locator("[data-tray]")).toHaveCount(0);
    await expect(sheet(page).getByRole("button", { name: "Scooter, ₹95,000" })).toBeVisible();
  });

  test("a weekend tried and not yet answered is still there after a reload", async ({ page }) => {
    await say(page, "Maybe a trip to the hills");
    await finishStarting(page);
    const id = (await page.locator("[data-tray]").first().getAttribute("data-tray")) as string;
    await tapOn(page, id, "2027-02-06");
    await expect(yes(page)).toBeVisible();
    await savedWhen(page, (r) => JSON.stringify(r).includes('"sat":"2027-02-06"'));
    await page.reload();
    await expect(yes(page)).toBeVisible();
    await expect(yes(page)).toHaveText(/^Yes, 5 to 7 Feb/);
  });

  test("tapping a block offers to change or remove it, and removing can be undone", async ({ page }) => {
    await say(page, "Half marathon on 21 Feb");
    await finishStarting(page);
    await page.getByLabel("Half marathon, Sunday 21 February").click();
    await expect(sheet(page).getByLabel("Name")).toHaveValue("Half marathon");
    await sheet(page).getByRole("button", { name: "Remove half marathon" }).click();
    await expect(page.getByLabel("Half marathon, Sunday 21 February")).toHaveCount(0);
    await note(page).getByRole("button", { name: "Undo" }).click();
    await expect(page.getByLabel("Half marathon, Sunday 21 February")).toBeVisible();
  });
});
