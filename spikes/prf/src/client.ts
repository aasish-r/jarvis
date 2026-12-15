// T4 spike page. Registers a passkey with PRF, wraps a fresh AMK on the first device, and unwraps it on any
// other device. Only `w1.` strings and standard WebAuthn responses (PRF results stripped) leave the browser.
// DOM writes use textContent only: the page runs under `require-trusted-types-for 'script'; trusted-types 'none'`.
import {
  AMK_KEY_ID,
  PRF_KEK_ID,
  amkFingerprint,
  b64u,
  deriveKek,
  fromB64u,
  generateAmkForWrapping,
  prfFingerprint,
  prfSalt,
  unwrapAmk,
  wrapCryptoKey,
  type AmkKeys,
} from "./crypto.ts";

type Json = Record<string, unknown>;
type PrfResults = { enabled?: boolean; results?: { first?: ArrayBuffer; second?: ArrayBuffer } };
type PKC = typeof PublicKeyCredential & {
  parseCreationOptionsFromJSON?: (o: Json) => PublicKeyCredentialCreationOptions;
  parseRequestOptionsFromJSON?: (o: Json) => PublicKeyCredentialRequestOptions;
  getClientCapabilities?: () => Promise<Record<string, boolean>>;
  signalUnknownCredential?: (o: { rpId: string; credentialId: string }) => Promise<void>;
};

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const show = (id: string, text: string) => {
  $(id).textContent = text;
};

class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
  ) {
    super(code);
  }
}

async function api(path: string, body: Json, method = "POST"): Promise<Json> {
  const res = await fetch(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const out = (await res.json()) as Json;
  if (!res.ok) throw new ApiError(res.status, String(out.error ?? res.status));
  return out;
}

// ---- WebAuthn JSON helpers (native parse*FromJSON when present, manual decode otherwise) ----

const pkc = () => globalThis.PublicKeyCredential as PKC;

function parseCreation(o: Json): PublicKeyCredentialCreationOptions {
  if (typeof pkc().parseCreationOptionsFromJSON === "function") return pkc().parseCreationOptionsFromJSON!(o);
  const user = o.user as Json;
  return {
    ...(o as object),
    challenge: fromB64u(o.challenge as string),
    user: { ...(user as object), id: fromB64u(user.id as string) },
    excludeCredentials: ((o.excludeCredentials as Json[]) ?? []).map((c) => ({
      ...(c as object),
      id: fromB64u(c.id as string),
    })),
  } as unknown as PublicKeyCredentialCreationOptions;
}

function parseRequest(o: Json): PublicKeyCredentialRequestOptions {
  if (typeof pkc().parseRequestOptionsFromJSON === "function") return pkc().parseRequestOptionsFromJSON!(o);
  return {
    ...(o as object),
    challenge: fromB64u(o.challenge as string),
    allowCredentials: ((o.allowCredentials as Json[]) ?? []).map((c) => ({ ...(c as object), id: fromB64u(c.id as string) })),
  } as unknown as PublicKeyCredentialRequestOptions;
}

/**
 * The credential as JSON for the server, with PRF results removed. `toJSON()` serialises
 * `clientExtensionResults.prf.results` as base64url, so sending it as-is would leak the PRF output.
 */
function toServerJSON(cred: PublicKeyCredential): Json {
  const j: Json =
    typeof (cred as { toJSON?: unknown }).toJSON === "function"
      ? (cred as unknown as { toJSON(): Json }).toJSON()
      : manualJSON(cred);
  const prf = (cred.getClientExtensionResults() as { prf?: PrfResults }).prf;
  j.clientExtensionResults = prf?.enabled !== undefined ? { prf: { enabled: prf.enabled } } : {};
  return j;
}

function manualJSON(cred: PublicKeyCredential): Json {
  const r = cred.response as AuthenticatorAttestationResponse & AuthenticatorAssertionResponse;
  const response: Json = { clientDataJSON: b64u(r.clientDataJSON) };
  if ("attestationObject" in r && r.attestationObject) {
    response.attestationObject = b64u(r.attestationObject);
    response.transports = r.getTransports?.() ?? [];
  } else {
    response.authenticatorData = b64u(r.authenticatorData);
    response.signature = b64u(r.signature);
    if (r.userHandle) response.userHandle = b64u(r.userHandle);
  }
  return {
    id: cred.id,
    rawId: b64u(cred.rawId),
    type: cred.type,
    authenticatorAttachment: cred.authenticatorAttachment ?? undefined,
    response,
    clientExtensionResults: {},
  };
}

async function signalUnknown(rpId: string | undefined, credentialId: string) {
  if (rpId && typeof pkc().signalUnknownCredential === "function") {
    await pkc().signalUnknownCredential!({ rpId, credentialId }).catch(() => undefined);
  }
}

function webauthnErrorText(e: unknown): string {
  const name = (e as { name?: string }).name;
  switch (name) {
    case "NotAllowedError":
      return "Cancelled or timed out.";
    case "InvalidStateError":
      return "A passkey for this user already exists on this authenticator.";
    case "SecurityError":
      return "RP ID or secure-context error.";
    case "AbortError":
      return "Aborted.";
    default:
      return e instanceof ApiError ? `Server said: ${e.code}` : `Error: ${name ?? "unknown"}`;
  }
}

// ---- IndexedDB: the AMK lives here as non-extractable CryptoKeys ----

interface Stored extends AmkKeys {
  credentialId: string;
  userId: string;
  userName: string;
}

function idb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open("prf-spike", 1);
    req.onupgradeneeded = () => req.result.createObjectStore("keys");
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function idbDo<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await idb();
  return new Promise<T>((resolve, reject) => {
    const req = fn(db.transaction("keys", mode).objectStore("keys"));
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  }).finally(() => db.close());
}

// ---- flows ----

let salt: Uint8Array<ArrayBuffer>;
const timings: Record<string, number> = {};

function setPrfUnsupported() {
  $("unsupported").hidden = false;
  show("status", "PRF not supported by this authenticator.");
  document.body.dataset.state = "prf-unsupported";
}

async function timed<T>(label: string, fn: () => Promise<T>): Promise<T> {
  const t = performance.now();
  try {
    return await fn();
  } finally {
    timings[label] = Math.round(performance.now() - t);
    show("timings", Object.entries(timings).map(([k, v]) => `${k} ${v} ms`).join(" · "));
  }
}

async function assertWithPrf(allow?: ArrayBuffer[]) {
  const opts = await api("/api/login/options", {});
  const publicKey = parseRequest(opts);
  if (allow) publicKey.allowCredentials = allow.map((id) => ({ type: "public-key", id }));
  publicKey.extensions = { ...(publicKey.extensions ?? {}), prf: { eval: { first: salt } } } as AuthenticationExtensionsClientInputs;
  const cred = (await timed("get", () => navigator.credentials.get({ publicKey }))) as PublicKeyCredential;
  const prf = (cred.getClientExtensionResults() as { prf?: PrfResults }).prf;
  let login: Json;
  try {
    login = await timed("verify", () => api("/api/login/verify", { response: toServerJSON(cred) }));
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) await signalUnknown(publicKey.rpId, cred.id);
    throw e;
  }
  return { rawId: new Uint8Array(cred.rawId), prf: prf?.results?.first, login };
}

async function holdAmk(keys: AmkKeys, prf: ArrayBuffer, info: Omit<Stored, keyof AmkKeys>, how: string) {
  await idbDo("readwrite", (s) => s.put({ ...keys, ...info } satisfies Stored, "amk"));
  show("prf-fp", await prfFingerprint(prf));
  await renderHeld(how);
}

async function renderHeld(how: string) {
  const stored = await idbDo<Stored | undefined>("readonly", (s) => s.get("amk"));
  if (!stored) {
    show("amk-fp", "—");
    show("held", "This device holds no AMK.");
    document.body.dataset.state = "locked";
    return;
  }
  show("amk-fp", await amkFingerprint(stored.hmac));
  show("user", `${stored.userName} (${stored.userId})`);
  show("cred", stored.credentialId);
  show(
    "held",
    `AMK in IndexedDB as non-extractable keys (extractable=${String(stored.aes.extractable || stored.hmac.extractable)}). ${how}`,
  );
  document.body.dataset.state = "unlocked";
}

/** First device: generate the AMK, wrap it under the PRF KEK, upload only the `w1.` string. */
async function firstDevice(prf: ArrayBuffer, rawId: Uint8Array, userId: string, userName: string, sessionToken: string) {
  const ctx = { userId, wrappedKeyId: AMK_KEY_ID, kekId: PRF_KEK_ID };
  const kek = await deriveKek(prf, rawId);
  const wrapped = await timed("wrap", async () => wrapCryptoKey(kek, await generateAmkForWrapping(), ctx));
  await api("/api/wrapped", { sessionToken, wrapped }, "PUT");
  const keys = await unwrapAmk(kek, wrapped, ctx);
  await holdAmk(keys, prf, { credentialId: b64u(rawId), userId, userName }, "Generated here and uploaded wrapped.");
}

async function register() {
  const userName = $<HTMLInputElement>("username").value.trim();
  if (!userName) return show("status", "Type a user name first.");
  show("status", "Creating passkey…");
  const opts = await api("/api/register/options", { userName });
  const publicKey = parseCreation(opts);
  publicKey.extensions = { ...(publicKey.extensions ?? {}), prf: { eval: { first: salt } } } as AuthenticationExtensionsClientInputs;
  const cred = (await timed("create", () => navigator.credentials.create({ publicKey }))) as PublicKeyCredential;
  const rawId = new Uint8Array(cred.rawId);
  const prf = (cred.getClientExtensionResults() as { prf?: PrfResults }).prf;
  let reg: Json;
  try {
    reg = await api("/api/register/verify", { response: toServerJSON(cred) });
  } catch (e) {
    await signalUnknown(publicKey.rp.id, cred.id);
    throw e;
  }
  show("cred", String(reg.credentialId));
  show("prf-source", prf?.results?.first ? "create (prf.results at creation)" : `get (enabled=${String(prf?.enabled)} at creation)`);
  if (!prf?.enabled && !prf?.results?.first) return setPrfUnsupported();

  let out = prf.results?.first;
  let sessionToken = String(reg.sessionToken);
  if (!out) {
    show("status", "PRF enabled without results; asserting once to get them…");
    const a = await assertWithPrf([cred.rawId]);
    if (!a.prf) return setPrfUnsupported();
    out = a.prf;
    sessionToken = String(a.login.sessionToken);
  }
  await firstDevice(out, rawId, String(reg.userId), String(reg.userName), sessionToken);
  show("status", "Registered. AMK wrapped and uploaded; this device holds it.");
}

async function unlock() {
  show("status", "Signing in with passkey…");
  const a = await assertWithPrf();
  show("prf-source", "get");
  if (!a.prf) return setPrfUnsupported();
  const userId = String(a.login.userId);
  const userName = String(a.login.userName);
  if (!a.login.wrapped) {
    await firstDevice(a.prf, a.rawId, userId, userName, String(a.login.sessionToken));
    show("status", "No AMK was stored for this passkey yet; generated and uploaded it from here.");
    return;
  }
  const ctx = { userId, wrappedKeyId: AMK_KEY_ID, kekId: PRF_KEK_ID };
  const kek = await deriveKek(a.prf, a.rawId);
  const keys = await timed("unwrap", () => unwrapAmk(kek, String(a.login.wrapped), ctx));
  await holdAmk(keys, a.prf, { credentialId: b64u(a.rawId), userId, userName }, "Unwrapped from the server's w1. string.");
  show("status", "Unlocked. Compare the fingerprints with your other device.");
}

async function forget() {
  await idbDo("readwrite", (s) => s.delete("amk"));
  show("prf-fp", "—");
  await renderHeld("");
  show("status", "Forgot the AMK on this device.");
}

function wire(id: string, fn: () => Promise<void>) {
  $(id).addEventListener("click", () => {
    const buttons = document.querySelectorAll<HTMLButtonElement>("button");
    buttons.forEach((b) => (b.disabled = true));
    fn()
      .catch((e: unknown) => show("status", webauthnErrorText(e)))
      .finally(() => buttons.forEach((b) => (b.disabled = false)));
  });
}

async function main() {
  salt = await prfSalt();
  if (!window.isSecureContext || !globalThis.PublicKeyCredential) {
    show("support", "WebAuthn is not available here (needs https or localhost).");
    document.querySelectorAll<HTMLButtonElement>("button").forEach((b) => (b.disabled = true));
    return;
  }
  const caps = (await pkc().getClientCapabilities?.().catch(() => undefined)) ?? {};
  const prfCap = caps["extension:prf"];
  show(
    "support",
    `extension:prf=${String(prfCap)} · passkeyPlatformAuthenticator=${String(caps.passkeyPlatformAuthenticator)} · parse*FromJSON=${String(
      typeof pkc().parseCreationOptionsFromJSON === "function",
    )}`,
  );
  if (prfCap === false) setPrfUnsupported();
  wire("register", register);
  wire("unlock", unlock);
  wire("forget", forget);
  await renderHeld("");
  document.body.dataset.ready = "true";
}

void main();
