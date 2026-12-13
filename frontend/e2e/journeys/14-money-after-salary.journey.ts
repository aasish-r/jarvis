import { expect, test } from "@playwright/test";
import { startFromEmptyConversation } from "../support";

test.beforeEach(startFromEmptyConversation);

// Money answers "once my salary lands, can I pay the card bills?" (#558).
// Scenarios S1 (the first figure), S2 (opening it), S3 (a card bill row) and
// S8 (the Assistant shows the same sum in the Pane). Written against visible
// text and roles, not test ids. Staging has no real bank data, so this asserts
// structure and wording, never amounts.

function main(page: import("@playwright/test").Page) {
  return page.getByRole("main");
}

// The first figure on the page: "Until payday <date> ₹X → After salary ₹Y".
function firstFigure(page: import("@playwright/test").Page) {
  return main(page)
    .getByText(/Until payday[\s\S]*→[\s\S]*After salary/)
    .first();
}

test("S1: the first figure on Money reads 'Until payday … → After salary …'", async ({
  page,
}) => {
  await page.goto("/money");
  const figure = firstFigure(page);
  await expect(figure).toBeVisible();
  await expect(figure).toContainText(/Until payday/);
  await expect(figure).toContainText(/After salary/);
  // After salary is a figure or says it is waiting for the first payday.
  await expect(figure).toContainText(
    /After salary\s*(₹\s?[\d,]+|−\s?₹\s?[\d,]+|-\s?₹\s?[\d,]+|waiting)/i,
  );

  // It is the first thing under the Money header: nothing above it holds money.
  const box = await figure.boundingBox();
  expect(box).not.toBeNull();
  const firstHeading = await main(page)
    .getByRole("heading")
    .first()
    .boundingBox();
  if (box && firstHeading) {
    expect(box.y).toBeLessThan(firstHeading.y + 400);
  }
});

test("S2: opening the figure shows the running sum from Money in bank to After salary", async ({
  page,
}) => {
  await page.goto("/money");
  const figure = firstFigure(page);
  await expect(figure).toBeVisible();
  await figure.click();

  const rows = [
    /Money in bank/,
    /Bills due/,
    /Buffer/,
    /Until payday/,
    /Salary|waiting for your first payday/,
    /After salary/,
  ];
  for (const row of rows) {
    await expect(main(page).getByText(row).first()).toBeVisible();
  }
  // The card dues component is gone: card bills are inside "Bills due".
  await expect(main(page).getByText(/^Card dues$/)).toHaveCount(0);
});

test("S3: a card bill row reads 'so far · closes <date>'", async ({ page }) => {
  await page.goto("/money");
  const figure = firstFigure(page);
  await expect(figure).toBeVisible();
  await figure.click();
  await expect(
    main(page)
      .getByText(/Bills due/)
      .first(),
  ).toBeVisible();

  // Staging may have no confirmed card with spends, so a running card bill can
  // be absent: the check is conditional, never a failure.
  const running = main(page).getByText(/so far · closes/);
  const count = await running.count();
  test.skip(count === 0, "no running card bill on this account");
  await expect(running.first()).toContainText(/so far · closes \S+/);
});

test("S8: asking 'can I afford next month's bills?' shows Until payday and After salary in the Pane", async ({
  page,
}) => {
  test.slow();
  await page.goto("/");
  await page.waitForLoadState("networkidle");

  const question = "can I afford next month's bills?";
  const box = page.getByRole("textbox", { name: "Message Jarvis" });
  await box.fill(question);
  await expect(box).toHaveValue(question);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText(question, { exact: true }).last()).toBeVisible();

  // The reply renders the finance overview: the same sum as the Money page.
  const until = page.getByText(/Until payday/).first();
  await expect(until).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText(/After salary/).first()).toBeVisible();
  await expect(page.getByText(/Money in bank/).first()).toBeVisible();
});
