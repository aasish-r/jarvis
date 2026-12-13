import { expect, test } from "@playwright/test";

// #563 AC3: a confirmed credit card nobody has named is asked about once, in the
// bell, and the answer is typed in place. Needs the card-name bell item (T1 + T2)
// deployed to staging. The bell item never opens a chat.

type Account = {
  id: string;
  name: string;
  kind: string;
  last4: string | null;
  is_archived?: boolean;
};

test("a card is named from the bell and the new name shows in Money", async ({
  page,
}) => {
  // The bell may take a while to list the card; the cleanup still needs time.
  test.setTimeout(90_000);
  // Random last 4 keeps parallel and repeated runs from colliding.
  const last4 = String(1000 + Math.floor(Math.random() * 9000));
  const chosen = `E2E Card ${String(Date.now()).slice(-6)}`;
  const question = `What do you call HDFC Bank Credit Card ••${last4}?`;

  await page.goto("/");
  const token = await page.evaluate(() => localStorage.getItem("jarvis_token"));
  expect(token).toBeTruthy();
  const headers = { Authorization: `Bearer ${token}` };

  // Cards earlier runs left unarchived (a run that timed out before its
  // cleanup) still ask for a name in the bell. Archive them: only this spec
  // makes cards with these names.
  const listed = await page.request.get("/api/finance/accounts", { headers });
  for (const a of listed.ok() ? ((await listed.json()) as Account[]) : []) {
    const ours =
      a.name === "HDFC Bank Credit Card" || a.name.startsWith("E2E Card ");
    if (a.kind === "credit_card" && ours && !a.is_archived) {
      await page.request.patch(`/api/finance/accounts/${a.id}`, {
        headers,
        data: { is_archived: true },
      });
    }
  }

  let accountId: string | null = null;
  try {
    // 1. A credit card with its default, bank-only name.
    const created = await page.request.post("/api/finance/accounts", {
      headers,
      data: {
        kind: "credit_card",
        name: "HDFC Bank Credit Card",
        institution: "HDFC Bank",
        last4,
      },
    });
    expect(created.ok(), `create card: ${created.status()}`).toBeTruthy();
    accountId = ((await created.json()) as { id: string }).id;

    // 2. The bell asks for its name.
    await page.goto("/");
    const bell = page.getByRole("button", { name: /^Notifications/ });
    await expect(async () => {
      await page.reload();
      await bell.click();
      await expect(page.getByText(question)).toBeVisible({ timeout: 3_000 });
    }).toPass({ timeout: 30_000 });

    // 3. Type a name and save: the item goes away, no chat opens.
    const url = page.url();
    const patched = page.waitForResponse(
      (res) =>
        res.request().method() === "PATCH" &&
        new URL(res.url()).pathname.endsWith(`/finance/accounts/${accountId}`),
    );
    // This card's own item: the bell can list other cards waiting for a name.
    const item = page
      .getByRole("menu")
      .or(page.getByRole("dialog"))
      .locator("form")
      .filter({ hasText: question });
    await item.getByRole("textbox", { name: "Card name" }).fill(chosen);
    await item.getByRole("button", { name: "Save" }).click();
    expect((await patched).ok()).toBeTruthy();
    await expect(page.getByText(question)).toHaveCount(0);
    expect(page.url()).toBe(url);

    // 4. Money shows the new name with the card's last 4.
    await page.goto("/money");
    await page.getByRole("button", { name: "Money settings" }).click();
    const row = page
      .getByRole("listitem")
      .filter({ hasText: chosen })
      .filter({ hasText: `••${last4}` });
    await expect(row.first()).toBeVisible();
    // A card with a bill shows "<name> ••<4>" under Bills due too; this card has
    // no statement yet, so there is no bill row to assert on staging.
  } finally {
    // 5. Always archive the card so the shared account stays usable.
    let leftover = accountId;
    if (!leftover) {
      const res = await page.request.get("/api/finance/accounts", { headers });
      const accounts = res.ok() ? ((await res.json()) as Account[]) : [];
      leftover = accounts.find((a) => a.last4 === last4)?.id ?? null;
    }
    if (leftover) {
      await page.request.patch(`/api/finance/accounts/${leftover}`, {
        headers,
        data: { is_archived: true },
      });
    }
  }
});
