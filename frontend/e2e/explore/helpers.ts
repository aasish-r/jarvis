import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";

export { expect, test };

/**
 * Saves a JPEG (quality 60, viewport 1280x800) to
 * `<missionDir>/evidence/s<N>-<name>.jpg`. `s<N>` comes from the spec file name.
 * `name` is the step: short, lowercase, hyphenated ("after-save").
 * Returns the path so the report can cite it.
 */
export async function shot(page: Page, name: string): Promise<string> {
  const mission = process.env.EXPLORE_MISSION;
  const spec = process.env.EXPLORE_SPEC ?? "s0";
  if (!mission) {
    throw new Error("EXPLORE_MISSION is not set; run via `npm run explore`.");
  }
  const dir = resolve(mission, "evidence");
  mkdirSync(dir, { recursive: true });
  const step = name.replace(/[^a-z0-9-]+/gi, "-");
  const path = resolve(dir, `${spec}-${step}.jpg`);
  await page.screenshot({ path, type: "jpeg", quality: 60 });
  return path;
}
