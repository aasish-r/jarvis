// Builds the unpacked extension: dist/ (production) or, with `--test`, dist-test/ (0.1 min alarm, loopback origin pre-granted).
import { build } from "esbuild";
import { mkdirSync, copyFileSync, writeFileSync, rmSync } from "node:fs";

const test = process.argv.includes("--test");
const ALARM_MINUTES = test ? 0.1 : 1; // production: 1 minute (chrome.alarms floor is 30 s in packed builds)
const OUT = test ? "dist-test" : "dist";
rmSync(OUT, { recursive: true, force: true });
mkdirSync(OUT, { recursive: true });

await build({
  entryPoints: { background: "src/background.ts", options: "src/options.ts", provision: "src/provision.ts" },
  bundle: true, format: "esm", target: "chrome120", outdir: OUT, sourcemap: false,
  define: { __ALARM_MINUTES__: String(ALARM_MINUTES) },
});
for (const f of ["options.html", "provision.html"]) copyFileSync(`src/${f}`, `${OUT}/${f}`);

const manifest = {
  manifest_version: 3,
  name: "Jarvis helper (spike)",
  version: "0.0.1",
  description: "Phase 0 spike: grants only the data categories a ready job needs while Chrome is open.",
  minimum_chrome_version: "120",
  permissions: ["alarms", "storage"],
  // No <all_urls>, no content scripts. Only the Worker's origin is ever granted, at runtime, from the options page.
  // Test build only: headless Chromium cannot click the permission prompt, so the loopback test origin is pre-granted.
  ...(test ? { host_permissions: ["http://127.0.0.1/*"] } : {}),
  optional_host_permissions: ["https://*/*", "http://localhost/*", "http://127.0.0.1/*"],
  background: { service_worker: "background.js", type: "module" },
  options_page: "options.html",
  content_security_policy: { extension_pages: "script-src 'self'; object-src 'self'" },
};
writeFileSync(`${OUT}/manifest.json`, JSON.stringify(manifest, null, 2));
console.log(`built ${OUT}/ (${test ? "test" : "prod"}, alarm ${ALARM_MINUTES} min)`);
