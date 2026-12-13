import { expect, test, type APIRequestContext } from "@playwright/test";
import { startFromEmptyConversation } from "../support";

test.beforeEach(startFromEmptyConversation);

// Synthetic, PAN-shaped values: never a real identifier.
const PAN = "ABCDE1234F"; // pragma: allowlist secret
const REPLACEMENT_PAN = "PQRST5678K"; // pragma: allowlist secret

type MemoryRow = {
  id: string;
  status: string;
  private?: { field: string } | null;
};

/** Forgets every active private PAN fact so the shared account is left clean. */
async function forgetPan(request: APIRequestContext, token: string) {
  const headers = { Authorization: `Bearer ${token}` };
  const res = await request.get("/api/memories", { headers });
  if (!res.ok()) return;
  const body = (await res.json()) as { memories?: MemoryRow[] } | MemoryRow[];
  const rows = Array.isArray(body) ? body : (body.memories ?? []);
  for (const row of rows) {
    if (row.private?.field === "pan" && row.status !== "forgotten") {
      await request.delete(`/api/memories/${row.id}`, { headers });
    }
  }
}

test("a private fact is saved privately, hidden in Settings, replaceable and forgettable", async ({
  page,
}) => {
  test.slow();
  await page.goto("/");
  const token = await page.evaluate(() => localStorage.getItem("jarvis_token"));
  expect(token).toBeTruthy();

  try {
    // AC10: tell Jarvis the PAN in the Conversation.
    const box = page.getByRole("textbox", { name: "Message Jarvis" });
    await box.fill(`my PAN is ${PAN}`);
    await page.getByRole("button", { name: "Send" }).click();
    await expect(box).toHaveValue("");
    // The reply is the first text after the echo that mentions it was saved.
    await expect(page.getByText(/saved/i).first()).toBeVisible({
      timeout: 90_000,
    });
    // Neither the reply nor the echoed message carries the value.
    await expect(page.getByText(PAN)).toHaveCount(0);

    // After a reload the transcript shows the stored turn masked.
    await page.reload();
    await expect(page.getByText(PAN)).toHaveCount(0);
    await expect(page.getByText("••••").first()).toBeVisible();

    // AC1: Settings → What Jarvis knows lists the PAN hidden, with Replace/Forget.
    await page.goto("/settings/memory");
    await expect(
      page.getByRole("heading", { name: "What Jarvis knows" }),
    ).toBeVisible();
    const row = page.getByRole("listitem").filter({ hasText: /\bPAN\b/ });
    await expect(row).toHaveCount(1);
    await expect(row.getByText(PAN)).toHaveCount(0);
    await expect(row.getByText(/hidden|••••/i).first()).toBeVisible();
    await expect(row.getByRole("button", { name: /^Replace/ })).toBeVisible();
    await expect(row.getByRole("button", { name: /^Forget/ })).toBeVisible();

    // AC1, AC3: Show reveals the PAN in its own row, with the caption; Hide puts it away.
    await row.getByRole("button", { name: /^Show\b/ }).click();
    await expect(row).toContainText(PAN);
    await expect(row.getByText("Hides in 30 s")).toBeVisible();
    await row.getByRole("button", { name: /^Hide\b/ }).click();
    await expect(page.getByText(PAN)).toHaveCount(0);
    await expect(row.getByText(/hidden|••••/i).first()).toBeVisible();

    // Replace works: the new value is taken and still never shown.
    await row.getByRole("button", { name: /^Replace/ }).click();
    // The replace field is a masked input (type=password has no textbox role).
    const editor = page.getByRole("listitem").filter({ hasText: /\bPAN\b/ });
    await editor.getByLabel(/^New PAN/).fill(REPLACEMENT_PAN);
    const saved = page.waitForResponse(
      (res) =>
        res.request().method() === "PUT" &&
        new URL(res.url()).pathname.endsWith("/memories/private"),
    );
    // Replacing makes a new row: wait for the list to refetch it before Forget,
    // or Forget would hit the replaced (already forgotten) row's id.
    const relisted = page.waitForResponse(
      (res) =>
        res.request().method() === "GET" &&
        new URL(res.url()).pathname.endsWith("/memories"),
    );
    await editor.getByRole("button", { name: /^(Save|Replace)/ }).click();
    expect((await saved).ok()).toBeTruthy();
    await relisted;
    await expect(page.getByText(REPLACEMENT_PAN)).toHaveCount(0);
    await expect(page.getByText(PAN)).toHaveCount(0);

    // Forget works: the row disappears.
    const forgotten = page.waitForResponse(
      (res) =>
        res.request().method() === "DELETE" &&
        /\/memories\/[^/]+$/.test(new URL(res.url()).pathname),
    );
    await page
      .getByRole("listitem")
      .filter({ hasText: /\bPAN\b/ })
      .getByRole("button", { name: /^Forget/ })
      .click();
    const confirm = page.getByRole("dialog").getByRole("button", {
      name: /^Forget/,
    });
    if (await confirm.isVisible().catch(() => false)) await confirm.click();
    expect((await forgotten).ok()).toBeTruthy();
    await expect(
      page.getByRole("listitem").filter({ hasText: /\bPAN\b/ }),
    ).toHaveCount(0);

    // AC1: Money settings no longer has a Statement identity or CAS password form.
    await page.goto("/money");
    await page.getByRole("button", { name: "Money settings" }).click();
    const drawer = page.getByRole("dialog");
    await expect(drawer).toBeVisible();
    await expect(drawer.getByText(/Statement identity/i)).toHaveCount(0);
    await expect(drawer.getByText(/CAS password/i)).toHaveCount(0);
  } finally {
    if (token) await forgetPan(page.request, token);
  }
});
