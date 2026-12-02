import { expect, test, type APIRequestContext } from "@playwright/test";

// #556 Settings revamp: a rail of six sections with a state line each (AC1,
// AC2), section addresses (AC3, AC4), and the memory-save marker that opens
// What Jarvis knows in the Pane (AC7, AC8).
// Seeded only through the public API, and forgotten in `finally`.

const SECTIONS = [
  "You",
  "What Jarvis knows",
  "Coach",
  "Notifications",
  "Connections",
  "Digital wellbeing",
];

type MemoryRow = { id: string; text: string; status: string };

async function listMemories(
  request: APIRequestContext,
  headers: Record<string, string>,
): Promise<MemoryRow[]> {
  const res = await request.get("/api/memories", { headers });
  if (!res.ok()) return [];
  const body = (await res.json()) as { memories?: MemoryRow[] } | MemoryRow[];
  return Array.isArray(body) ? body : (body.memories ?? []);
}

test("Settings opens on a section rail with a state line per entry and section addresses", async ({
  page,
}) => {
  await page.goto("/settings/memory");
  const rail = page.getByRole("navigation", { name: "Settings sections" });
  await expect(rail).toBeVisible();

  // AC1: six sections in order.
  const links = rail.getByRole("link");
  await expect(links).toHaveCount(SECTIONS.length);
  for (const [i, label] of SECTIONS.entries()) {
    const link = links.nth(i);
    await expect(link).toContainText(label);
    // AC2: a state line beyond the label.
    const text = ((await link.innerText()) ?? "").trim();
    expect(text.length, `${label} has a state line`).toBeGreaterThan(
      label.length,
    );
  }

  // AC4: the address opens that section with its entry marked.
  await expect(
    rail.getByRole("link", { name: /^What Jarvis knows/ }),
  ).toHaveAttribute("aria-current", "page");
  await expect(
    page.getByRole("region", { name: "What Jarvis knows" }),
  ).toBeVisible();

  // AC3: picking an entry changes the address; Back returns.
  await rail.getByRole("link", { name: /^Coach/ }).click();
  await expect(page).toHaveURL(/\/settings\/coach$/);
  await expect(page.getByRole("region", { name: "Coach" })).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(/\/settings\/memory$/);
  await expect(
    page.getByRole("region", { name: "What Jarvis knows" }),
  ).toBeVisible();
});

test("A saved memory's marker opens What Jarvis knows in the Pane at that memory", async ({
  page,
}) => {
  test.slow();
  await page.goto("/");
  const token = await page.evaluate(() => localStorage.getItem("jarvis_token"));
  expect(token).toBeTruthy();
  const headers = { Authorization: `Bearer ${token}` };
  const marker = `E2E ${Math.random().toString(36).slice(2, 8)}`;

  try {
    const box = page.getByRole("textbox", { name: "Message Jarvis" });
    await box.fill(`Please remember: ${marker} no calls on Sunday mornings`);
    await page.getByRole("button", { name: "Send" }).click();

    // AC7: an action marker under the reply, "Saved under <group>".
    const marked = page.getByRole("button", { name: /^Saved under / });
    await expect(marked.first()).toBeVisible({ timeout: 90_000 });
    await marked.first().click();

    // AC8: the Pane shows What Jarvis knows with the new memory marked.
    await expect(
      page.getByRole("heading", { name: "What Jarvis knows" }),
    ).toBeVisible();
    const row = page
      .locator('[aria-current="true"]')
      .filter({ hasText: marker });
    await expect(row).toHaveCount(1);
    await expect(
      page.getByRole("textbox", { name: "Message Jarvis" }),
    ).toBeVisible();

    // Forget works on it there.
    await row.getByRole("button", { name: /^Forget/ }).click();
    const confirm = page.getByRole("button", { name: /^(Forget|Confirm)/ });
    if ((await confirm.count()) > 0) await confirm.last().click();
    await expect(
      page.getByRole("listitem").filter({ hasText: marker }),
    ).toHaveCount(0);
  } finally {
    for (const m of await listMemories(page.request, headers)) {
      if (m.text.includes(marker) && m.status !== "forgotten") {
        await page.request.delete(`/api/memories/${m.id}`, { headers });
      }
    }
  }
});
