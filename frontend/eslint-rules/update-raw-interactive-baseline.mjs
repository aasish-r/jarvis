/**
 * Regenerates eslint-rules/raw-interactive-baseline.json.
 *
 * Run from frontend/:  npm run lint:baseline
 *
 * Runs ESLint's Node API with ONLY `design-system/no-raw-interactive` over the
 * same files the app-wide block covers (src/**\/*.{ts,tsx}, minus src/ui and
 * tests) and writes the sorted, frontend-relative paths of files that have
 * findings. Deterministic; stale entries (deleted or since-fixed files) are
 * dropped. Files in the baseline get the rule at `warn`, all others `error`.
 * Shrink the list by migrating a file, then re-run this script.
 */
import { ESLint } from "eslint";
import { writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import designSystem from "./design-system.js";
import { rawInteractiveFiles, rawInteractiveIgnores } from "./scope.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const eslint = new ESLint({
  cwd: root,
  overrideConfigFile: true,
  overrideConfig: [
    { ignores: rawInteractiveIgnores },
    {
      files: rawInteractiveFiles,
      plugins: { "design-system": designSystem },
      languageOptions: {
        parser: (await import("typescript-eslint")).default.parser,
      },
      rules: { "design-system/no-raw-interactive": "warn" },
    },
  ],
});
const results = await eslint.lintFiles(["src"]);
const files = results
  .filter((r) => r.messages.length > 0)
  .map((r) => path.relative(root, r.filePath).split(path.sep).join("/"))
  .sort();
const note =
  "Files that still use raw interactive elements. Rule is `warn` here, `error` elsewhere. Regenerate with `npm run lint:baseline`; do not hand-edit.";
writeFileSync(
  path.join(root, "eslint-rules/raw-interactive-baseline.json"),
  JSON.stringify({ note, files }, null, 2) + "\n",
);
console.log(`baseline: ${files.length} files`);
