import { expect, test, type Page } from "@playwright/test";

// Health follow-ups (#555): Episodes ▾ on a condition card (AC24, AC25) and
// Day ▾ on the Food card (AC6). Data is seeded and cleaned through the API;
// nothing here asks the Assistant to delete anything.

type Headers = { Authorization: string };

async function authHeaders(page: Page): Promise<Headers> {
  await page.goto("/");
  const token = await page.evaluate(() => localStorage.getItem("jarvis_token"));
  expect(token).toBeTruthy();
  return { Authorization: `Bearer ${token}` };
}

function composer(page: Page) {
  return page.getByRole("textbox", { name: "Message Jarvis" });
}

async function tell(page: Page, text: string) {
  // Wait for the page to settle so a late render can't clear the draft.
  await page.waitForLoadState("networkidle");
  await composer(page).fill(text);
  await expect(composer(page)).toHaveValue(text);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText(text, { exact: true }).last()).toBeVisible();
}

function todayIso(): string {
  const d = new Date();
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${mm}-${dd}`;
}

test("AC24/AC25: a told episode shows a receipt and a condition card; Episodes ▾ lists it; Undo removes it", async ({
  page,
}) => {
  test.slow();
  const token = Math.random().toString(36).slice(2, 8);
  const receipt = page.getByText(/for today,? \w{3},? \w{3} \d{1,2}/i);
  const wristCards = page.getByRole("article", { name: /wrist/i });

  await page.goto("/health");
  await expect(page.getByRole("main")).toBeVisible();
  await page.waitForLoadState("networkidle");
  const cardsBefore = await wristCards.count();

  await tell(
    page,
    `my left wrist hurt again today, about 6 out of 10 (ref ${token})`,
  );

  // A close name may exist on the shared account: Jarvis asks which condition.
  const asked = page
    .getByText(/which condition|a new condition|same as|did you mean/i)
    .last();
  await expect(receipt.last().or(asked)).toBeVisible({ timeout: 90_000 });
  if (!(await receipt.last().isVisible())) {
    await tell(page, "a new condition");
  }
  await expect(receipt.last()).toBeVisible({ timeout: 90_000 });
  const undo = page.getByRole("button", { name: "Undo" }).last();
  await expect(undo).toBeVisible();

  // The condition card shows without a reload.
  const card = wristCards.first();
  await expect(card).toBeVisible({ timeout: 30_000 });

  const episodesButton = card.getByRole("button", { name: "Episodes ▾" });
  await episodesButton.click();
  const list = card.getByRole("list");
  const today = list.getByText(/severity 6 of 10/);
  await expect(today.first()).toBeVisible();
  const episodesBefore = await today.count();

  await undo.click();

  if (cardsBefore === 0) {
    // The condition was new: the card leaves with its only episode.
    await expect(wristCards).toHaveCount(0, { timeout: 30_000 });
  } else {
    await expect(today).toHaveCount(episodesBefore - 1, { timeout: 30_000 });
  }
});

test("AC6: Day ▾ on the Food card lists today's meal; deleting it there updates the card", async ({
  page,
  request,
}) => {
  const headers = await authHeaders(page);
  const name = `E2E meal ${Math.random().toString(36).slice(2, 8)}`;

  const created = await request.post("/api/nutrition/logs", {
    headers,
    data: {
      date: todayIso(),
      meal_type: "snack",
      description: name,
      meal_name: name,
      total_kcal: 321,
    },
  });
  expect(created.ok(), await created.text()).toBeTruthy();
  const meal = (await created.json()) as { id: string };

  try {
    // API-created meals start pending_review; the card only counts confirmed.
    const confirmed = await request.patch(`/api/nutrition/logs/${meal.id}`, {
      headers,
      data: { status: "confirmed" },
    });
    expect(confirmed.ok(), await confirmed.text()).toBeTruthy();

    await page.goto("/health");
    const card = page.getByRole("article", { name: "Food", exact: true });
    await expect(card).toBeVisible();
    await page.waitForLoadState("networkidle");
    const textBefore = await card.innerText();

    await card.getByRole("button", { name: "Day ▾" }).click();
    const row = card.getByRole("button", { name: new RegExp(name) });
    await expect(row).toBeVisible();

    // Open the row to reach its Delete control, then confirm "Yes".
    await row.click();
    await card.getByRole("button", { name: "Delete", exact: true }).click();
    await card.getByRole("button", { name: "Yes", exact: true }).click();

    await expect(card.getByText(name)).toHaveCount(0);
    await expect.poll(async () => card.innerText()).not.toBe(textBefore);
  } finally {
    const gone = await request.delete(`/api/nutrition/logs/${meal.id}`, {
      headers,
    });
    // 404: the test already deleted it through the UI.
    expect(gone.ok() || gone.status() === 404).toBeTruthy();
  }
});
