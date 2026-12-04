import { expect, test } from "@playwright/test";

test("a wallet shows in the Today section, takes a balance, and never moves Available", async ({
  page,
}) => {
  // The name carries a unique token, so parallel runs never collide.
  const name = `E2E wallet ${String(Date.now()).slice(-7)}`;

  await page.goto("/");
  const token = await page.evaluate(() => localStorage.getItem("jarvis_token"));
  expect(token).toBeTruthy();
  const headers = { Authorization: `Bearer ${token}` };

  let accountId: string | null = null;
  // "₹38,600" → 38600; Available may be negative ("−₹1,200").
  const rupees = (text: string) => {
    const digits = Number(text.replace(/[^\d.]/g, ""));
    return /[−-]\s*₹/.test(text) ? -digits : digits;
  };

  try {
    await page.goto("/money");
    const available = page.getByTestId("money-available");
    await expect(available).toBeVisible();
    const availableBefore = await available.innerText();

    // Create a wallet account with no balance through Money settings.
    await page.getByRole("button", { name: "Money settings" }).click();
    await page.getByRole("button", { name: "Add account" }).click();
    const modal = page.getByRole("dialog", { name: "Add an account" });
    await modal.getByLabel("Name").fill(name);
    await modal
      .getByLabel("Kind")
      .selectOption({ label: "Wallet (FASTag, Amazon Pay)" });
    const created = page.waitForResponse(
      (res) =>
        res.request().method() === "POST" &&
        new URL(res.url()).pathname.endsWith("/finance/accounts"),
    );
    await modal.getByRole("button", { name: "Add account" }).click();
    const createdBody = (await (await created).json()) as { id: string };
    accountId = createdBody.id;
    await expect(modal).toHaveCount(0);
    await page.keyboard.press("Escape");

    // AC7: the Today section lists it with "Set balance" and the footnote.
    const today = page.getByTestId("money-today");
    await expect(today).toBeVisible();
    const wallets = today.getByTestId("money-wallets");
    await expect(wallets).toBeVisible();
    await expect(wallets.getByText(name)).toBeVisible();
    await expect(wallets.getByText("Not part of Available")).toBeVisible();
    await expect(today.getByText(/spent this month/)).toHaveCount(0);
    const setBalance = wallets.getByRole("button", {
      name: `Set balance for ${name}`,
    });
    await expect(setBalance).toBeVisible();

    // AC8: stating a balance shows it on the wallet line.
    await setBalance.click();
    const editor = page.getByRole("dialog", { name: `${name} balance` });
    await editor.getByLabel("Balance").fill("1240");
    await editor.getByRole("button", { name: "Save" }).click();
    await expect(editor).toHaveCount(0);
    const row = page.getByTestId(`money-wallet-${accountId}`);
    await expect(row.getByTestId("wallet-balance")).toHaveText(/₹\s?1,240/);
    await expect(
      wallets.getByRole("button", { name: `Correct balance for ${name}` }),
    ).toBeVisible();

    // AC7: the wallet's ₹1,240 never reaches Available (other runs on the shared
    // account may move it, so check the wallet's own amount is not in the change).
    await page.reload();
    await expect(available).toBeVisible();
    const change =
      rupees(await available.innerText()) - rupees(availableBefore);
    expect(change).not.toBe(1240);
  } finally {
    // Always archive the wallet so the shared account stays usable.
    let leftover = accountId;
    if (!leftover) {
      // The create response was never read: find the wallet by its unique name.
      const res = await page.request.get("/api/finance/accounts", { headers });
      const accounts = res.ok()
        ? ((await res.json()) as { id: string; name: string }[])
        : [];
      leftover = accounts.find((a) => a.name === name)?.id ?? null;
    }
    if (leftover) {
      await page.request.patch(`/api/finance/accounts/${leftover}`, {
        headers,
        data: { is_archived: true },
      });
    }
  }
});
