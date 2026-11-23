import { expect, test } from "@playwright/test";

test("a wallet shows in the Wallets block, takes a balance, and never moves Available", async ({
  page,
}) => {
  // The name carries a unique token, so parallel runs never collide.
  const name = `E2E wallet ${String(Date.now()).slice(-7)}`;

  await page.goto("/");
  const token = await page.evaluate(() => localStorage.getItem("jarvis_token"));
  expect(token).toBeTruthy();
  const headers = { Authorization: `Bearer ${token}` };

  let accountId: string | null = null;
  page.on("response", async (res) => {
    if (
      res.request().method() === "POST" &&
      new URL(res.url()).pathname.endsWith("/finance/accounts") &&
      res.ok()
    ) {
      const body = (await res.json().catch(() => null)) as {
        id?: string;
        name?: string;
      } | null;
      if (body?.name === name && body.id) accountId = body.id;
    }
  });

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
    await modal.getByRole("button", { name: "Add account" }).click();
    await expect(modal).toHaveCount(0);
    await page.keyboard.press("Escape");

    // AC7: the Wallets block lists it with "Set balance" and the footnote.
    const wallets = page.getByTestId("money-wallets");
    await expect(wallets).toBeVisible();
    await expect(wallets.getByText(name)).toBeVisible();
    await expect(wallets.getByText("Not part of Available")).toBeVisible();
    const setBalance = wallets.getByRole("button", {
      name: `Set balance for ${name}`,
    });
    await expect(setBalance).toBeVisible();

    // AC8: stating a balance shows it in the block.
    await setBalance.click();
    const editor = page.getByRole("dialog", { name: `${name} balance` });
    await editor.getByLabel("Balance").fill("1240");
    await editor.getByRole("button", { name: "Save" }).click();
    await expect(editor).toHaveCount(0);
    await expect(wallets.getByTestId("wallet-balance")).toHaveText(/₹\s?1,240/);
    await expect(
      wallets.getByRole("button", { name: `Correct balance for ${name}` }),
    ).toBeVisible();

    // AC7: Available is unchanged by the wallet.
    await expect(available).toBeVisible();
    expect(await available.innerText()).toBe(availableBefore);
  } finally {
    // Always archive the wallet so the shared account stays usable.
    if (accountId) {
      await page.request.patch(`/api/finance/accounts/${accountId}`, {
        headers,
        data: { is_archived: true },
      });
    }
  }
});
