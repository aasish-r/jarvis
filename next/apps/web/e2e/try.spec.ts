// AC1, AC3 and AC4 on Meera's sample: no sign-in and no typing, by mouse, by finger and by keyboard.
import { expect, test } from "@playwright/test";
import {
  dragOn,
  headline,
  isPhone,
  keysOn,
  no,
  open,
  pieces,
  sampleReady,
  sheet,
  tapOn,
  touchDragOn,
  yes,
} from "./support.ts";

test.beforeEach(async ({ page }) => {
  await open(page);
  await sampleReady(page);
});

test.describe("AC1: the first thing seen is a try", () => {
  test("a sample week opens with no sign-in and nothing to type, and says what to do", async ({ page }) => {
    await expect(page.getByText("Meera wants to go to Goa. Put it on a weekend.")).toBeVisible();
    await expect(page.locator("input:visible, textarea:visible")).toHaveCount(0);
    await expect(page.getByRole("button", { name: /sign in|log in|create an account/i })).toHaveCount(0);
    // Meera is plainly made up, so nobody mistakes the sample for their own weeks.
    await expect(page.getByText("Meera is made up.")).toBeVisible();
  });

  test("putting Goa on a weekend by mouse moves something, with no typing", async ({ page }) => {
    await dragOn(page, "goa", "2027-01-16");
    await expect(headline(page)).toContainText("It fits.");
    await expect(page.getByLabel(/Shop hours on 16 Jan loses its place/)).toBeVisible();
    await expect(page.locator(".wk-moved").first()).toBeVisible();
    await expect(page.locator("input:visible, textarea:visible")).toHaveCount(0);
  });

  test("by keyboard: Enter picks it up, arrows choose a weekend, Enter puts it down on the answer", async ({
    page,
  }) => {
    await keysOn(page, "goa", 3);
    await expect(headline(page)).toHaveText("You’d miss Kiln install.");
    // Focus has moved to the answer, so the next key decides.
    await expect(yes(page)).toBeFocused();
  });

  test("by keyboard: Escape while carrying puts it back and changes nothing", async ({ page }) => {
    const before = await pieces(page);
    await page.locator("[data-tray=goa]").focus();
    await page.keyboard.press("Enter");
    await expect(page.locator("[data-drop]").first()).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(page.locator("[data-drop]")).toHaveCount(0);
    await expect(page.locator("[data-tray=goa]")).toBeFocused();
    expect(await pieces(page)).toEqual(before);
  });

  test("by touch: tap Goa, tap a weekend", async ({ page }, info) => {
    test.skip(!isPhone(info), "a finger is the phone project");
    await tapOn(page, "goa", "2027-01-16", "tap");
    await expect(headline(page)).toContainText("It fits.");
    await expect(page.getByLabel(/Shop hours on 16 Jan loses its place/)).toBeVisible();
  });

  test("by touch: carry Goa with a finger and lift it over a weekend", async ({ page }, info) => {
    test.skip(!isPhone(info), "a finger is the phone project");
    await touchDragOn(page, "goa", "2027-01-16");
    await expect(headline(page)).toContainText("It fits.");
    await expect(page.getByLabel(/Shop hours on 16 Jan loses its place/)).toBeVisible();
  });

  test("a mouse tap on a weekend works on the phone-sized screen too", async ({ page }, info) => {
    test.skip(isPhone(info), "the desktop project is the one with a mouse");
    await tapOn(page, "goa", "2027-01-16");
    await expect(page.getByLabel(/Shop hours on 16 Jan loses its place/)).toBeVisible();
  });
});

test.describe("AC3: what a yes takes, then Yes, No and undo", () => {
  test("a yes that lands on a piece of something else shows that piece lose its place or move", async ({ page }) => {
    await tapOn(page, "goa", "2027-01-02");
    // The long run moves to a Wednesday: the piece that moves is marked, and the headline says where it goes.
    await expect(headline(page)).toContainText("Long run on Wednesday instead");
    await expect(page.locator(".wk-moved").first()).toBeVisible();
    await expect(yes(page)).toHaveText("Yes, and move the long run");
  });

  test("Yes keeps it: Goa leaves the tray and sits on the weekend", async ({ page }) => {
    await tapOn(page, "goa", "2027-01-16");
    await yes(page).click();
    await expect(page.locator("[data-tray=goa]")).toHaveCount(0);
    await expect(page.getByLabel(/^Goa, 15 to 17 Jan/).first()).toBeVisible();
  });

  test("No changes nothing: the weeks and the tray are exactly as they were", async ({ page }) => {
    const before = await pieces(page);
    await tapOn(page, "goa", "2027-01-16");
    await expect(page.getByLabel(/loses its place/)).toBeVisible();
    await no(page).click();
    await expect(page.locator("[data-tray=goa]")).toBeVisible();
    await expect(page.getByLabel(/loses its place/)).toHaveCount(0);
    await expect(page.locator(".wk-moved")).toHaveCount(0);
    expect(await pieces(page)).toEqual(before);
  });

  test("undo puts it back: Ctrl+Z after a Yes returns Goa to the tray", async ({ page }) => {
    const before = await pieces(page);
    await tapOn(page, "goa", "2027-01-16");
    await yes(page).click();
    await expect(page.locator("[data-tray=goa]")).toHaveCount(0);
    await page.keyboard.press("Control+z");
    await expect(page.locator("[data-tray=goa]")).toBeVisible();
    expect(await pieces(page)).toEqual(before);
  });

  test("on the sample, a Yes can be taken back without a keyboard shortcut", async ({ page }, info) => {
    test.skip(!isPhone(info), "a phone has no Ctrl+Z; this is the touch way back");
    await tapOn(page, "goa", "2027-01-16", "tap");
    await yes(page).tap();
    await expect(page.locator("[data-tray=goa]")).toHaveCount(0);
    // Whatever the way back is called, a person who only has a finger must find one.
    await expect(page.getByRole("button", { name: /undo/i })).toBeVisible();
  });

  test("another weekend can be tried after No, and each shows its own cost", async ({ page }) => {
    await tapOn(page, "goa", "2027-01-16");
    await no(page).click();
    await tapOn(page, "goa", "2027-01-09");
    await expect(headline(page)).toHaveText("You’d miss Kiln install.");
    await expect(yes(page)).toHaveText("Yes anyway");
  });
});

test.describe("AC4: nothing in the way, and a blank day is never free", () => {
  test("a weekend with nothing in it says so in the plain words", async ({ page }) => {
    await tapOn(page, "goa", "2026-12-19");
    await expect(headline(page)).toHaveText("It fits. Nothing I know of has to move.");
    await expect(page.locator(".try-lost > *")).toHaveCount(0);
  });

  test("no sheet, tray or weekend ever calls a day free", async ({ page }) => {
    for (const sat of ["2026-12-19", "2027-01-02", "2027-01-09", "2027-01-16", "2027-02-27"]) {
      await tapOn(page, "goa", sat);
      await expect(sheet(page)).not.toContainText(/\bfree\b|\bempty day\b|\bavailable\b/i);
      await no(page).click();
    }
    await expect(page.locator("body")).not.toContainText(/\bfree\b/i);
  });

  test("the words of a try carry no score, streak or odds", async ({ page }) => {
    await tapOn(page, "goa", "2027-01-16");
    await expect(sheet(page)).not.toContainText(/\d+\s?%|score|streak|odds|chance|you should|you must/i);
  });
});

test.describe("the example, and reading a week", () => {
  test("the first words say it is an example, and “Start mine” is always in sight", async ({ page }) => {
    const first = (await page.locator(".ws-top").innerText()).split(/\s+/).slice(0, 5).join(" ");
    expect(first.toLowerCase()).toContain("example");
    await expect(page.getByRole("button", { name: "Start mine" })).toBeVisible();
    await tapOn(page, "goa", "2027-01-16");
    await expect(page.getByRole("button", { name: "Start mine" })).toBeVisible();
    await yes(page).click();
    await expect(page.getByRole("button", { name: "Start mine" })).toBeVisible();
  });

  test("a tap on a week’s date opens it in place, every name readable, and a tap closes it", async ({ page }) => {
    const week = page.getByRole("button", { name: "Week of 4 Jan" });
    await week.click();
    await expect(week).toHaveAttribute("aria-expanded", "true");
    const days = page.locator(".wk-days");
    await expect(days).toContainText("Mon 4");
    await expect(days).toContainText("Kiln install");
    await expect(days).toContainText("Sun 10");
    await days.click({ position: { x: 4, y: 4 } });
    await expect(page.locator(".wk-days")).toHaveCount(0);
  });

  test("a block too small for its name opens its week, where the name can be read", async ({ page }) => {
    await page.locator("button.wk-box:not(.wk-named)").first().click();
    await expect(page.locator(".wk-days")).toBeVisible();
    await expect(page.locator(".wk-days .wk-name").first()).not.toBeEmpty();
  });

  test("by keyboard, the weeks can be reached and a week opened and closed again", async ({ page }) => {
    const week = page.getByRole("button", { name: "Week of 4 Jan" });
    await week.focus();
    await page.keyboard.press("Enter");
    await expect(page.locator(".wk-days")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.locator(".wk-days")).toHaveCount(0);
  });
});
