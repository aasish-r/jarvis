// Runs one throwaway exploration spec in its OWN Playwright process (and so its
// own headless browser). Usage:
//   npm run explore -- <spec path> --mission <missionDir>
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync } from "node:fs";
import { basename, dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const frontend = resolve(here, "../..");
const repoRoot = resolve(frontend, "..");
const args = process.argv.slice(2);
const mIdx = args.indexOf("--mission");
const missionArg = mIdx >= 0 ? args[mIdx + 1] : undefined;
const specArg = args.find((a, i) => !a.startsWith("--") && i !== mIdx + 1);

if (!specArg || !missionArg) {
  console.error("Usage: npm run explore -- <spec path> --mission <missionDir>");
  process.exit(2);
}

// Paths may be relative to where the agent stands, the repo root or frontend/.
const pick = (p) =>
  [resolve(process.cwd(), p), resolve(repoRoot, p), resolve(frontend, p)].find(
    existsSync,
  );
const spec = pick(specArg);
const missionDir = pick(missionArg) ?? resolve(process.cwd(), missionArg);
if (!spec) {
  console.error(`Spec not found: ${specArg}`);
  process.exit(2);
}
if (!existsSync(resolve(frontend, "e2e/.auth/state.json"))) {
  console.error(
    "No auth state. Run `make e2e-staging` (or `npx playwright test --project=setup`) first.",
  );
  process.exit(2);
}
mkdirSync(resolve(missionDir, "evidence"), { recursive: true });

const result = spawnSync(
  process.execPath,
  [
    resolve(frontend, "node_modules/@playwright/test/cli.js"),
    "test",
    "--config",
    resolve(here, "playwright.explore.config.ts"),
  ],
  {
    cwd: frontend,
    stdio: "inherit",
    env: {
      ...process.env,
      EXPLORE_MISSION: missionDir,
      EXPLORE_SPEC: basename(spec).replace(/\.spec\.ts$/, ""),
      EXPLORE_SPEC_DIR: dirname(spec),
    },
  },
);
process.exit(result.status ?? 1);
