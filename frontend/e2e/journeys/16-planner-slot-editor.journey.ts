import {
  expect,
  test,
  type APIRequestContext,
  type Locator,
  type Page,
} from "@playwright/test";
import { savedToken, STATE_FILE } from "./../support";

// The planner's slot editor: pressing elsewhere closes it, and a slot can be
// deleted (with Undo). Slots are created and removed through the API, with a
// unique token in every title. Times are plain wall-clock in the account's
// zone (the browser and TZ both run in it), as the UI sends them.

// A fixed window so the editor's placement is the same on every run.
test.use({ viewport: { width: 1280, height: 800 } });

function headers() {
  return { Authorization: `Bearer ${savedToken(STATE_FILE)}` };
}

function pad(n: number) {
  return String(n).padStart(2, "0");
}

/** Today in the account's zone (the browser/TZ zone), as YYYY-MM-DD. */
function today(): string {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function wall(hhmm: string): string {
  return `${today()}T${hhmm}:00`;
}

async function createSlot(
  request: APIRequestContext,
  title: string,
  start: string,
  end: string,
): Promise<string> {
  const res = await request.post("/api/planner/slots", {
    headers: headers(),
    data: {
      title,
      block_type: "focus",
      life_area: "work",
      source: "manual",
      starts_at: wall(start),
      ends_at: wall(end),
    },
  });
  expect(
    res.ok(),
    `create slot: ${res.status()} ${await res.text()}`,
  ).toBeTruthy();
  return ((await res.json()) as { id: string }).id;
}

async function deleteSlot(request: APIRequestContext, id: string) {
  await request
    .delete(`/api/planner/slots/${id}?scope=this`, { headers: headers() })
    .catch(() => undefined);
}

type Block = { id: string; title: string; status: string };

async function dayBlocks(request: APIRequestContext): Promise<Block[]> {
  const res = await request.get(`/api/planner/day?date=${today()}`, {
    headers: headers(),
  });
  expect(res.ok()).toBeTruthy();
  return ((await res.json()) as { scheduled_blocks: Block[] }).scheduled_blocks;
}

// The planner's first-run setup card covers the grid until dismissed. Dismissing
// it would change the shared account's settings, so for this browser only the
// GET /api/settings response is rewritten to hide it. Nothing is saved.
async function hideSetupCard(page: Page) {
  await page.route(/\/api\/settings(\?.*)?$/, async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    const real = await route.fetch();
    const json = (await real.json()) as Record<string, unknown>;
    await route.fulfill({
      response: real,
      json: { ...json, show_planner_setup: false },
    });
  });
}

async function openPlanner(page: Page) {
  await hideSetupCard(page);
  await page.goto("/planner");
  await expect(
    page.getByRole("heading", { name: "Planner", level: 1 }),
  ).toBeVisible();
  await expect(
    page.getByRole("grid", { name: "Daily time grid" }),
  ).toBeVisible();
}

function slotBlock(page: Page, token: string) {
  return page.getByRole("gridcell", { name: new RegExp(token) });
}

// The grid scrolls itself on load. Wait until it stops, then put the block's top
// edge at `targetY` (viewport coordinates).
async function placeBlock(grid: Locator, block: Locator, targetY: number) {
  let last = -1;
  await expect
    .poll(
      async () => {
        const now = await grid.evaluate((el) => el.scrollTop);
        const settled = now === last;
        last = now;
        return settled;
      },
      { intervals: [300] },
    )
    .toBe(true);
  await expect
    .poll(
      async () => {
        const bb = await block.boundingBox();
        if (!bb) return Infinity;
        const delta = bb.y - targetY;
        if (Math.abs(delta) >= 2) {
          await grid.evaluate((el, d) => {
            el.scrollTop += d;
          }, delta);
        }
        return Math.abs(delta);
      },
      { intervals: [100] },
    )
    .toBeLessThan(2);
}

test("planner slot editor: pressing elsewhere closes it", async ({
  page,
  request,
}) => {
  const token = `E2E-EDIT-${Date.now().toString(36)}`;
  const ids: string[] = [];
  try {
    ids.push(await createSlot(request, `${token} A`, "09:00", "09:30"));
    ids.push(await createSlot(request, `${token} B`, "09:30", "10:00"));
    await openPlanner(page);

    const grid = page.getByRole("grid", { name: "Daily time grid" });
    const blockA = slotBlock(page, `${token} A`);
    const blockB = slotBlock(page, `${token} B`);
    const editor = page.getByRole("dialog", { name: "Edit slot" });
    const title = editor.getByRole("textbox", { name: /Slot title/i });
    const createForm = page.getByLabel(/^Create slot at/);

    // A sits near the bottom, so its editor opens above it and B (directly
    // below A) stays reachable.
    await expect(blockA).toBeVisible();
    await placeBlock(grid, blockA, 680);

    const openA = async () => {
      if (await editor.isVisible()) {
        await page.keyboard.press("Escape");
        await expect(editor).toBeHidden();
      }
      await blockA.click();
      await expect(editor).toBeVisible();
      await expect(title).toHaveValue(new RegExp(`${token} A`));
    };

    // Pressing empty grid closes it and does not open a create form.
    await openA();
    const box = await editor.boundingBox();
    // The left gutter of the grid, a strip the editor does not cover.
    const x = 400;
    const y = 400;
    expect(
      box &&
        x >= box.x &&
        x <= box.x + box.width &&
        y >= box.y &&
        y <= box.y + box.height,
      "test point must not sit under the editor",
    ).toBeFalsy();
    await page.mouse.click(x, y);
    await expect(editor).toBeHidden();
    await expect(createForm).toHaveCount(0);

    // Pressing another block switches editors.
    await openA();
    await blockB.click();
    await expect(editor).toBeVisible();
    await expect(title).toHaveValue(new RegExp(`${token} B`));

    // Escape closes.
    await page.keyboard.press("Escape");
    await expect(editor).toBeHidden();

    // Pressing inside keeps it open.
    await openA();
    await title.click();
    await editor.getByText("Life area", { exact: true }).click();
    await expect(editor).toBeVisible();
    await expect(title).toHaveValue(new RegExp(`${token} A`));

    // Pressing the open slot's own block closes it and does not reopen it.
    await blockA.click();
    await expect(editor).toBeHidden();
    await expect(createForm).toHaveCount(0);
  } finally {
    for (const id of ids) await deleteSlot(request, id);
  }
});

test("planner slot delete: gone with an Undo toast, Undo restores it, delete again stays gone", async ({
  page,
  request,
}) => {
  const token = `E2E-DEL-${Date.now().toString(36)}`;
  let slotId: string | undefined;
  try {
    slotId = await createSlot(request, token, "15:00", "15:30");
    await openPlanner(page);

    const block = slotBlock(page, token);
    await expect(block).toBeVisible();
    await block.click();
    const editor = page.getByRole("dialog", { name: "Edit slot" });
    await expect(editor).toBeVisible();
    await editor.getByRole("button", { name: "Delete", exact: true }).click();

    // Gone at once; a one-off slot asks no question; the toast offers Undo.
    await expect(
      page.getByRole("dialog", { name: "Delete repeating slot" }),
    ).toHaveCount(0);
    await expect(block).toHaveCount(0);
    await expect(page.getByText(`Deleted "${token}".`)).toBeVisible();
    await expect
      .poll(async () =>
        (await dayBlocks(request)).some((b) => b.title === token),
      )
      .toBe(false);

    await page.getByRole("button", { name: "Undo" }).click();
    await expect(block).toBeVisible();
    await expect
      .poll(
        async () =>
          (await dayBlocks(request)).find((b) => b.title === token)?.id,
      )
      .toBe(slotId);

    // Delete again and reload: it stays gone.
    await block.click();
    await editor.getByRole("button", { name: "Delete", exact: true }).click();
    await expect(block).toHaveCount(0);
    await page.reload();
    await expect(
      page.getByRole("grid", { name: "Daily time grid" }),
    ).toBeVisible();
    await expect(slotBlock(page, token)).toHaveCount(0);
    expect((await dayBlocks(request)).some((b) => b.title === token)).toBe(
      false,
    );
  } finally {
    if (slotId) await deleteSlot(request, slotId);
  }
});

test("planner slot delete: a done slot shows Delete and Undo restores it as done", async ({
  page,
  request,
}) => {
  const token = `E2E-DONE-${Date.now().toString(36)}`;
  let slotId: string | undefined;
  try {
    // The very start of the day, so it is in the past when it is marked done.
    slotId = await createSlot(request, token, "00:00", "00:15");
    const done = await request.post(`/api/planner/slots/${slotId}/complete`, {
      headers: headers(),
    });
    expect(
      done.ok(),
      `complete: ${done.status()} ${await done.text()}`,
    ).toBeTruthy();

    await openPlanner(page);
    const block = slotBlock(page, token);
    // Midnight is above the grid's first scroll position; scroll it into view.
    await block.scrollIntoViewIfNeeded();
    await expect(block).toBeVisible();
    await block.click();
    const editor = page.getByRole("dialog", { name: "Edit slot" });
    await expect(editor).toBeVisible();
    await editor.getByRole("button", { name: "Delete", exact: true }).click();

    await expect(block).toHaveCount(0);
    await expect(page.getByText(`Deleted "${token}".`)).toBeVisible();
    await expect
      .poll(async () =>
        (await dayBlocks(request)).some((b) => b.title === token),
      )
      .toBe(false);

    await page.getByRole("button", { name: "Undo" }).click();
    await expect(slotBlock(page, token)).toBeVisible();
    await expect
      .poll(async () =>
        (await dayBlocks(request)).find((b) => b.title === token),
      )
      .toMatchObject({ id: slotId, status: "done" });
  } finally {
    if (slotId) await deleteSlot(request, slotId);
  }
});
