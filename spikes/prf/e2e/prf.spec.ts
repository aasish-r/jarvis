// AC2 in a browser: register with PRF on one profile, unlock on a fresh profile with the same (synced) credential,
// and prove no request ever carried the PRF output, the KEK or the AMK.
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import {
  AMK_KEY_ID,
  PRF_KEK_ID,
  amkFingerprintFromBytes,
  b64u,
  deriveKek,
  deriveKekBytes,
  fromB64u,
  prfFingerprint,
  unwrapRaw,
} from "../src/crypto.ts";

type Captured = { url: string; body: string };

async function addAuthenticator(page: Page, hasPrf = true) {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("WebAuthn.enable", { enableUI: false });
  const { authenticatorId } = await cdp.send("WebAuthn.addVirtualAuthenticator", {
    options: {
      protocol: "ctap2",
      ctap2Version: "ctap2_1",
      transport: "internal",
      hasResidentKey: true,
      hasUserVerification: true,
      isUserVerified: true,
      hasPrf,
      automaticPresenceSimulation: true,
      defaultBackupEligibility: true,
      defaultBackupState: true,
    },
  });
  return { cdp, authenticatorId };
}

function capture(context: BrowserContext, into: Captured[]) {
  context.on("request", (r) => into.push({ url: r.url(), body: r.postData() ?? "" }));
}

async function openPage(context: BrowserContext, consoleErrors: string[]) {
  const page = await context.newPage();
  page.on("console", (m) => {
    if (m.type() === "error") consoleErrors.push(m.text());
  });
  page.on("pageerror", (e) => consoleErrors.push(e.message));
  await page.goto("/");
  await expect(page.locator("body")).toHaveAttribute("data-ready", "true");
  return page;
}

/** Evaluate PRF directly in the page, independent of the app, so the test knows the secret to look for. */
async function prfOutputFromPage(page: Page, credentialId: string): Promise<Uint8Array> {
  const out = await page.evaluate(async (credId) => {
    const dec = (s: string) => Uint8Array.from(atob(s.replaceAll("-", "+").replaceAll("_", "/")), (c) => c.charCodeAt(0));
    const salt = await crypto.subtle.digest("SHA-256", new TextEncoder().encode("jarvis-prf-v1"));
    const cred = (await navigator.credentials.get({
      publicKey: {
        challenge: crypto.getRandomValues(new Uint8Array(32)),
        allowCredentials: [{ type: "public-key", id: dec(credId) }],
        userVerification: "required",
        extensions: { prf: { eval: { first: salt } } } as AuthenticationExtensionsClientInputs,
      },
    })) as PublicKeyCredential;
    const r = (cred.getClientExtensionResults() as { prf?: { results?: { first: ArrayBuffer } } }).prf?.results?.first;
    return r ? Array.from(new Uint8Array(r)) : null;
  }, credentialId);
  expect(out, "virtual authenticator returned PRF results").not.toBeNull();
  return new Uint8Array(out!);
}

function encodings(bytes: Uint8Array): string[] {
  const buf = Buffer.from(bytes);
  return [b64u(bytes), buf.toString("hex"), buf.toString("hex").toUpperCase(), buf.toString("base64")];
}

test("register → wrap → upload; fresh profile unlocks the same AMK; server never sees PRF or AMK", async ({ browser }) => {
  const requests: Captured[] = [];
  const consoleErrors: string[] = [];
  const userName = `spike-${Date.now()}`;

  // ---- Device A: register ----
  const ctxA = await browser.newContext();
  capture(ctxA, requests);
  const pageA = await openPage(ctxA, consoleErrors);
  const a = await addAuthenticator(pageA);
  await pageA.getByLabel("User name").fill(userName);
  await pageA.getByRole("button", { name: "Create passkey" }).click();
  await expect(pageA.locator("body")).toHaveAttribute("data-state", "unlocked");
  const amkFpA = (await pageA.locator("#amk-fp").textContent())!;
  const prfFpA = (await pageA.locator("#prf-fp").textContent())!;
  const prfSourceA = (await pageA.locator("#prf-source").textContent())!;
  const timingsA = (await pageA.locator("#timings").textContent())!;
  expect(amkFpA).toMatch(/^[0-9a-f]{16}$/);
  expect(prfFpA).toMatch(/^[0-9a-f]{16}$/);
  await expect(pageA.locator("#held")).toContainText("extractable=false");

  // The key survives a reload: it is in IndexedDB, not in page memory.
  await pageA.reload();
  await expect(pageA.locator("body")).toHaveAttribute("data-state", "unlocked");
  await expect(pageA.locator("#amk-fp")).toHaveText(amkFpA);

  // ---- Device B: a fresh profile on the same synced passkey ----
  // The CDP virtual authenticator cannot export a credential's PRF (hmac-secret) seed: WebAuthn.Credential has no
  // field for it, so a credential copied into another browser context returns no PRF at all (see the test below).
  // The faithful stand-in for "fresh profile, same synced passkey" is therefore: keep the authenticator (the
  // passkey provider), wipe every byte of site state (IndexedDB, storage, cache), and reload.
  const origin = new URL(pageA.url()).origin;
  await a.cdp.send("Storage.clearDataForOrigin", { origin, storageTypes: "all" });
  const pageB = pageA;
  await pageB.reload();
  await expect(pageB.locator("body")).toHaveAttribute("data-ready", "true");
  await expect(pageB.locator("body")).toHaveAttribute("data-state", "locked");
  await expect(pageB.locator("#amk-fp")).toHaveText("—");
  await expect(pageB.locator("#prf-fp")).toHaveText("—");

  const verifyResponse = pageB.waitForResponse((r) => r.url().endsWith("/api/login/verify"));
  await pageB.getByRole("button", { name: "Sign in with passkey and unlock" }).click();
  const login = (await (await verifyResponse).json()) as { wrapped: string; userId: string; credentialId: string };
  await expect(pageB.locator("body")).toHaveAttribute("data-state", "unlocked");
  await expect(pageB.locator("#status")).toContainText("Unlocked");
  await expect(pageB.locator("#prf-source")).toHaveText("get");
  const timingsB = (await pageB.locator("#timings").textContent())!;

  // Same PRF output and same AMK on both "devices".
  await expect(pageB.locator("#prf-fp")).toHaveText(prfFpA);
  await expect(pageB.locator("#amk-fp")).toHaveText(amkFpA);

  // ---- Independent check: recompute the secrets the server must never see ----
  const credBytes = fromB64u(login.credentialId);
  const prf = await prfOutputFromPage(pageB, login.credentialId);
  expect(await prfFingerprint(prf as Uint8Array<ArrayBuffer>)).toBe(prfFpA);
  const ctx = { userId: login.userId, wrappedKeyId: AMK_KEY_ID, kekId: PRF_KEK_ID };
  const amk = await unwrapRaw(await deriveKek(prf as Uint8Array<ArrayBuffer>, credBytes), login.wrapped, ctx);
  expect(amk).toHaveLength(32);
  expect(await amkFingerprintFromBytes(amk)).toBe(amkFpA);
  const kek = await deriveKekBytes(prf as Uint8Array<ArrayBuffer>, credBytes);

  const secrets = [...encodings(prf), ...encodings(amk), ...encodings(kek)];
  const apiRequests = requests.filter((r) => new URL(r.url).pathname.startsWith("/api/"));
  expect(apiRequests.length).toBeGreaterThanOrEqual(5);
  for (const r of requests) {
    for (const s of secrets) {
      expect(r.url.includes(s), `secret in URL ${r.url}`).toBe(false);
      expect(r.body.includes(s), `secret in body of ${r.url}`).toBe(false);
    }
  }
  // The only key material uploaded is the w1. string.
  const uploads = requests.filter((r) => r.url.endsWith("/api/wrapped"));
  expect(uploads).toHaveLength(1);
  expect(JSON.parse(uploads[0].body).wrapped).toBe(login.wrapped);

  // Nothing violated the CSP during the flow, and Trusted Types is enforced (the probe's own violation comes after).
  expect(consoleErrors).toEqual([]);
  const ttBlocked = await pageB.evaluate(() => {
    try {
      document.body.innerHTML = "<b>x</b>";
      return false;
    } catch (e) {
      return e instanceof TypeError;
    }
  });
  expect(ttBlocked).toBe(true);

  console.log(
    `[measure] prf-from=${prfSourceA} | device A ${timingsA} | device B ${timingsB} | w1 length ${login.wrapped.length}`,
  );
  await ctxA.close();
});

test("a passkey copied without its PRF secret signs in but shows the unsupported state", async ({ browser }) => {
  // Device A registers and uploads a wrapped AMK.
  const ctxA = await browser.newContext();
  const pageA = await openPage(ctxA, []);
  const a = await addAuthenticator(pageA);
  await pageA.getByLabel("User name").fill(`copy-${Date.now()}`);
  await pageA.getByRole("button", { name: "Create passkey" }).click();
  await expect(pageA.locator("body")).toHaveAttribute("data-state", "unlocked");
  const { credentials } = await a.cdp.send("WebAuthn.getCredentials", { authenticatorId: a.authenticatorId });
  expect(credentials).toHaveLength(1);

  // A new browser context gets the CDP export: private key and user handle, but no hmac-secret seed.
  const requests: Captured[] = [];
  const ctxB = await browser.newContext();
  capture(ctxB, requests);
  const pageB = await openPage(ctxB, []);
  const b = await addAuthenticator(pageB);
  await b.cdp.send("WebAuthn.addCredential", { authenticatorId: b.authenticatorId, credential: credentials[0] });
  await pageB.getByRole("button", { name: "Sign in with passkey and unlock" }).click();
  await expect(pageB.locator("body")).toHaveAttribute("data-state", "prf-unsupported");
  await expect(pageB.locator("#unsupported")).toBeVisible();
  // The signature still verified server-side; the page just never had a KEK, so nothing was unwrapped or uploaded.
  expect(requests.some((r) => r.url.endsWith("/api/login/verify"))).toBe(true);
  expect(requests.some((r) => r.url.endsWith("/api/wrapped"))).toBe(false);
  await expect(pageB.locator("#amk-fp")).toHaveText("—");
  await ctxA.close();
  await ctxB.close();
});

test("an authenticator without PRF shows the unsupported state and uploads nothing", async ({ browser }) => {
  const requests: Captured[] = [];
  const ctx = await browser.newContext();
  capture(ctx, requests);
  const page = await openPage(ctx, []);
  await addAuthenticator(page, false);
  await page.getByLabel("User name").fill(`noprf-${Date.now()}`);
  await page.getByRole("button", { name: "Create passkey" }).click();
  await expect(page.locator("body")).toHaveAttribute("data-state", "prf-unsupported");
  await expect(page.locator("#unsupported")).toBeVisible();
  await expect(page.locator("#status")).toHaveText("PRF not supported by this authenticator.");
  expect(requests.some((r) => r.url.endsWith("/api/wrapped"))).toBe(false);
  await ctx.close();
});

test("the server refuses any WebAuthn response that carries PRF results", async ({ request }) => {
  const fake = {
    id: "AAAA",
    rawId: "AAAA",
    type: "public-key",
    response: { clientDataJSON: b64u(new TextEncoder().encode('{"challenge":"x"}')), authenticatorData: "", signature: "" },
    clientExtensionResults: { prf: { enabled: true, results: { first: "c2VjcmV0" } } },
  };
  for (const path of ["/api/login/verify", "/api/register/verify"]) {
    const res = await request.post(path, { data: { response: fake } });
    expect(res.status()).toBe(400);
    expect(await res.json()).toEqual({ error: "prf_output_must_not_be_sent" });
  }
  const put = await request.put("/api/wrapped", { data: { sessionToken: "nope", wrapped: "w1.prf:amk:1.x.y" } });
  expect(put.status()).toBe(400);
});

test("the page ships a strict CSP with Trusted Types", async ({ request }) => {
  const res = await request.get("/");
  const csp = res.headers()["content-security-policy"];
  expect(csp).toContain("require-trusted-types-for 'script'");
  expect(csp).toContain("script-src 'self'");
  expect(csp).not.toContain("unsafe");
});

