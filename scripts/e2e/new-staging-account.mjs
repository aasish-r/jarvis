#!/usr/bin/env node
// Owner-run only; agents must not mint credentials.
//
// Creates the shared staging E2E test account and stores its credentials:
//   1. generates a strong random password (never printed),
//   2. registers the account on STAGING ONLY via POST /api/auth/register,
//   3. writes the gitignored frontend/e2e/.env.e2e.local (refuses to overwrite),
//   4. sets the E2E_EMAIL and E2E_PASSWORD repo secrets with `gh secret set`,
//      passing each value on stdin so it never appears in argv or the terminal.
//
// Usage (repo root, signed in to gh with admin on the repo):
//   node scripts/e2e/new-staging-account.mjs [email]
// Default email: e2e-bot2@jarvis-assist.help. E2E_BASE_URL may point at
// staging only; any other host is refused.
import { spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const STAGING_HOST = "staging.jarvis-assist.help";
const REPO = "aasish-r/jarvis";

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const envFile = resolve(repoRoot, "frontend/e2e/.env.e2e.local");

function fail(message) {
  console.error(`new-staging-account: ${message}`);
  process.exit(1);
}

const email = process.argv[2] || "e2e-bot2@jarvis-assist.help";
if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) fail(`not an email: ${email}`);

const baseURL = process.env.E2E_BASE_URL || `https://${STAGING_HOST}`;
const url = new URL(baseURL);
const host = url.hostname.replace(/\.$/, "").toLowerCase();
if (host !== STAGING_HOST || url.protocol !== "https:") {
  fail(
    `refusing ${url.origin}: this script only targets https://${STAGING_HOST}.`,
  );
}

if (existsSync(envFile)) {
  fail(
    `${envFile} already exists. Move it aside first; it is never overwritten.`,
  );
}

// 32 random bytes, base64url: ~256 bits, no shell-hostile characters.
const password = randomBytes(32).toString("base64url");

const res = await fetch(new URL("/api/auth/register", url.origin), {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ email, password, name: "E2E Bot" }),
});
if (!res.ok) {
  const detail = await res.text().catch(() => "");
  fail(`register failed (${res.status}): ${detail.slice(0, 200)}`);
}
console.log(`Registered ${email} on ${url.origin}.`);

writeFileSync(envFile, `E2E_EMAIL=${email}\nE2E_PASSWORD=${password}\n`, {
  flag: "wx",
  mode: 0o600,
});
console.log(`Wrote ${envFile} (gitignored).`);

for (const [name, value] of [
  ["E2E_EMAIL", email],
  ["E2E_PASSWORD", password],
]) {
  const gh = spawnSync("gh", ["secret", "set", name, "--repo", REPO], {
    input: value,
    stdio: ["pipe", "inherit", "inherit"],
  });
  if (gh.status !== 0) {
    fail(
      `gh secret set ${name} failed. The account exists and ${envFile} holds its credentials; set the secret by hand from that file.`,
    );
  }
  console.log(`Set repo secret ${name}.`);
}
console.log(
  "Done. The password was not printed; it lives in the file above and the repo secret.",
);
