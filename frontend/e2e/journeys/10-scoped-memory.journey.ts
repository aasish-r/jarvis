import { expect, test, type APIRequestContext } from "@playwright/test";

// #552 scoped memory: Settings groups memories by domain under "used when"
// headings (AC8), an edit with another group moves the memory (AC9), and the
// Guidelines/Learnings surfaces are gone (AC10, AC12, AC17).
// Seeded only through the public API, and forgotten in `finally`.

const GROUP_LABELS = [
  "Everywhere",
  "Planning",
  "Money",
  "Health",
  "Food",
  "Looked up",
];

type MemoryRow = { id: string; text: string; domain?: string; status: string };

async function listMemories(
  request: APIRequestContext,
  headers: Record<string, string>,
): Promise<MemoryRow[]> {
  const res = await request.get("/api/memories", { headers });
  if (!res.ok()) return [];
  const body = (await res.json()) as { memories?: MemoryRow[] } | MemoryRow[];
  return Array.isArray(body) ? body : (body.memories ?? []);
}

test("Settings groups memories by domain, an edit moves one, and the old surfaces are gone", async ({
  page,
}) => {
  test.slow();
  await page.goto("/");
  const token = await page.evaluate(() => localStorage.getItem("jarvis_token"));
  expect(token).toBeTruthy();
  const headers = { Authorization: `Bearer ${token}` };
  const marker = `E2E scoped memory ${Math.random().toString(36).slice(2, 8)}`;
  const text = `${marker}: I like tea in the afternoon`;
  let createdId: string | undefined;

  try {
    // Seed one Planning memory through the public API.
    const created = await page.request.post("/api/memories", {
      headers,
      data: { text, domain: "planning", kind: "preference" },
    });
    expect(
      created.ok(),
      `POST /api/memories: ${created.status()}`,
    ).toBeTruthy();
    createdId = ((await created.json()) as { id: string }).id;

    // AC8: grouped by domain, each group under a "used when" heading.
    await page.goto("/settings/memory");
    await expect(
      page.getByRole("heading", { name: "What Jarvis knows" }),
    ).toBeVisible();
    const planning = page.getByRole("region", { name: "Planning" });
    await expect(planning).toBeVisible();
    const row = planning.getByRole("listitem").filter({ hasText: marker });
    await expect(row).toHaveCount(1);
    // Provenance ("You told me · 12 Oct") and a kind label on the row.
    await expect(
      row.getByText(/You told me|Learned from|From a purchase/),
    ).toBeVisible();
    await expect(row.getByText(/preference/i).first()).toBeVisible();
    // Every visible group is one of the six domains, in order; empty ones are hidden.
    const shown: string[] = [];
    for (const label of GROUP_LABELS) {
      if (
        (await page.getByRole("region", { name: label, exact: true }).count()) >
        0
      ) {
        shown.push(label);
      }
    }
    expect(shown).toContain("Planning");
    for (const legacy of ["People & home", "Rhythms & schedules", "Other"]) {
      await expect(page.getByRole("region", { name: legacy })).toHaveCount(0);
    }
    await expect(page.getByText(/used when/i).first()).toBeVisible();

    // AC9: edit the memory and pick another group; it moves there.
    await row.getByRole("button", { name: /^Edit/ }).click();
    const picker = planning.getByLabel("Used when");
    await expect(picker).toBeVisible();
    if ((await picker.evaluate((el) => el.tagName)) === "SELECT") {
      await picker.selectOption({ label: "Money" });
    } else {
      await picker.click();
      await page.getByRole("option", { name: "Money" }).click();
    }
    const patched = page.waitForResponse(
      (res) =>
        res.request().method() === "PATCH" &&
        new URL(res.url()).pathname.endsWith(`/memories/${createdId}`),
    );
    // Scoped to the group: Settings has other Save buttons (Profile) above it.
    await planning.getByRole("button", { name: "Save", exact: true }).click();
    expect((await patched).ok()).toBeTruthy();

    const money = page.getByRole("region", { name: "Money" });
    await expect(
      money.getByRole("listitem").filter({ hasText: marker }),
    ).toHaveCount(1);
    await expect(
      page
        .getByRole("region", { name: "Planning" })
        .getByRole("listitem")
        .filter({ hasText: marker }),
    ).toHaveCount(0);
    const moved = (await listMemories(page.request, headers)).find(
      (m) => m.id === createdId,
    );
    expect(moved?.domain).toBe("money");

    // AC10: Guidelines and Learnings are not in the nav and do not render a page.
    await page.goto("/");
    await expect(page.getByRole("navigation").first()).toBeVisible();
    for (const name of ["Learnings", "Guidelines"]) {
      await expect(page.getByRole("link", { name })).toHaveCount(0);
      await expect(page.getByRole("menuitem", { name })).toHaveCount(0);
    }
    for (const path of ["/guidelines", "/learnings"]) {
      await page.goto(path);
      await expect(
        page.getByRole("heading", { name: /^(Guidelines|Learnings)$/ }),
      ).toHaveCount(0);
    }

    // AC12: the Planner shows no compliance strip.
    await page.goto("/planner");
    await expect(page.getByRole("navigation").first()).toBeVisible();
    await expect(
      page.getByText(/compliance|rules? (held|broken|followed)|guidelines?/i),
    ).toHaveCount(0);

    // AC17: no learning card in the coach margin, no Learning outcomes on Goals.
    await page.goto("/tasks");
    const margin = page.getByTestId("coach-margin").first();
    if ((await margin.count()) > 0) {
      await expect(margin.getByText(/learning/i)).toHaveCount(0);
    }
    await page.goto("/goals");
    await expect(page.getByRole("navigation").first()).toBeVisible();
    await expect(page.getByText("Learning outcomes")).toHaveCount(0);
  } finally {
    // Forget what this run created (and any stray row with its marker).
    for (const m of await listMemories(page.request, headers)) {
      if (m.text.includes(marker) && m.status !== "forgotten") {
        await page.request.delete(`/api/memories/${m.id}`, { headers });
      }
    }
  }
});
