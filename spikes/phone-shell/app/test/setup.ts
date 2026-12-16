// Generate the seed once if missing (it is build output, not committed).
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";

export default function setup() {
  const app = fileURLToPath(new URL("..", import.meta.url));
  if (!existsSync(`${app}/public/seed/year.json`) || !existsSync(`${app}/.seed/expected.json`)) {
    execFileSync(process.execPath, ["--experimental-transform-types", "--no-warnings", `${app}/scripts/gen-seed.ts`, "--force"], { stdio: "inherit" });
  }
}
