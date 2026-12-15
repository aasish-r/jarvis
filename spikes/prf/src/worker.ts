// T4 spike Worker: serves the static page and a small passkey + wrapped-key API.
// One SQLite-backed Durable Object (PrfStore) holds challenges, credentials, sessions and `w1.` strings.
// The server never receives the PRF output, the KEK or the AMK: it rejects any body that carries PRF results.
// Never log request bodies, keys or PRF material here.
import type { DurableObjectNamespace, DurableObjectState, Fetcher, SqlStorage } from "@cloudflare/workers-types/index";
import {
  generateAuthenticationOptions,
  generateRegistrationOptions,
  verifyAuthenticationResponse,
  verifyRegistrationResponse,
} from "@simplewebauthn/server";
import type { AuthenticationResponseJSON, RegistrationResponseJSON } from "@simplewebauthn/server";
import { b64u, fromB64u } from "./crypto.ts";

interface Env {
  ASSETS: Fetcher;
  STORE: DurableObjectNamespace;
}

const CSP = [
  "default-src 'none'",
  "script-src 'self'",
  "style-src 'self'",
  "connect-src 'self'",
  "img-src 'self'",
  "base-uri 'none'",
  "form-action 'none'",
  "frame-ancestors 'none'",
  "require-trusted-types-for 'script'",
  "trusted-types 'none'",
].join("; ");

const SECURITY_HEADERS: Record<string, string> = {
  "Content-Security-Policy": CSP,
  "Cross-Origin-Opener-Policy": "same-origin",
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
  "Permissions-Policy": "publickey-credentials-create=(self), publickey-credentials-get=(self)",
};

function withHeaders(res: Response, extra: Record<string, string> = {}): Response {
  const out = new Response(res.body, res);
  for (const [k, v] of Object.entries({ ...SECURITY_HEADERS, ...extra })) out.headers.set(k, v);
  return out;
}

function json(body: unknown, status = 200): Response {
  return withHeaders(
    new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }),
    { "Cache-Control": "no-store" },
  );
}

const err = (code: string, status: number) => json({ error: code }, status);

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);
    if (url.pathname.startsWith("/api/")) {
      const stub = env.STORE.get(env.STORE.idFromName("prf-spike"));
      // workers-types' Request/Response are structurally the DOM ones at runtime.
      return withHeaders((await stub.fetch(request as never)) as unknown as Response, { "Cache-Control": "no-store" });
    }
    const asset = (await env.ASSETS.fetch(request as never)) as unknown as Response;
    return withHeaders(asset);
  },
};

const RP_NAME = "Jarvis PRF spike";
const CHALLENGE_TTL_MS = 5 * 60_000;
const SESSION_TTL_MS = 15 * 60_000;
// w1.prf:amk:1.<12-byte iv>.<32-byte key + 16-byte tag>
const WRAPPED_RE = /^w1\.prf:amk:1\.[A-Za-z0-9_-]{16}\.[A-Za-z0-9_-]{64}$/;

interface CredentialRow {
  id: string;
  userId: string;
  userName: string;
  publicKey: string;
  counter: number;
  transports: string;
  wrapped: string | null;
  [k: string]: SqlStorageValue;
}
type SqlStorageValue = ArrayBuffer | string | number | null;

/** Reject any client JSON that carries PRF output (results), at any depth under clientExtensionResults. */
function carriesPrfResults(response: { clientExtensionResults?: unknown }): boolean {
  const ext = response.clientExtensionResults as { prf?: { results?: unknown } } | undefined;
  return ext?.prf?.results !== undefined;
}

function challengeOf(response: { response: { clientDataJSON: string } }): string {
  const clientData = JSON.parse(new TextDecoder().decode(fromB64u(response.response.clientDataJSON))) as {
    challenge: string;
  };
  return clientData.challenge;
}

export class PrfStore {
  private sql: SqlStorage;

  constructor(state: DurableObjectState) {
    this.sql = state.storage.sql;
    this.sql.exec(`
      CREATE TABLE IF NOT EXISTS challenges (challenge TEXT PRIMARY KEY, kind TEXT NOT NULL, userName TEXT, userId TEXT, expiresAt INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS credentials (id TEXT PRIMARY KEY, userId TEXT NOT NULL, userName TEXT NOT NULL,
        publicKey TEXT NOT NULL, counter INTEGER NOT NULL, transports TEXT NOT NULL, backedUp INTEGER NOT NULL,
        deviceType TEXT NOT NULL, aaguid TEXT NOT NULL, createdAt INTEGER NOT NULL, wrapped TEXT, wrappedAt INTEGER);
      CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, credentialId TEXT NOT NULL, expiresAt INTEGER NOT NULL);
    `);
  }

  async fetch(request: Request): Promise<Response> {
    const url = new URL(request.url);
    const rpID = url.hostname;
    const origin = url.origin;
    const route = `${request.method} ${url.pathname}`;
    try {
      const body = request.method === "POST" || request.method === "PUT" ? await request.json() : {};
      switch (route) {
        case "POST /api/register/options":
          return await this.registerOptions(body as { userName?: unknown }, rpID);
        case "POST /api/register/verify":
          return await this.registerVerify(body as { response: RegistrationResponseJSON }, rpID, origin);
        case "POST /api/login/options":
          return await this.loginOptions(rpID);
        case "POST /api/login/verify":
          return await this.loginVerify(body as { response: AuthenticationResponseJSON }, rpID, origin);
        case "PUT /api/wrapped":
          return this.putWrapped(body as { sessionToken?: unknown; wrapped?: unknown });
        default:
          return err("not_found", 404);
      }
    } catch (e) {
      // Error names only: messages from verification can echo client data.
      return err(e instanceof SyntaxError ? "bad_json" : "verification_failed", 400);
    }
  }

  private purge() {
    const now = Date.now();
    this.sql.exec("DELETE FROM challenges WHERE expiresAt < ?", now);
    this.sql.exec("DELETE FROM sessions WHERE expiresAt < ?", now);
  }

  private takeChallenge(challenge: string, kind: string) {
    this.purge();
    const row = this.sql
      .exec<{ userName: string | null; userId: string | null }>(
        "DELETE FROM challenges WHERE challenge = ? AND kind = ? RETURNING userName, userId",
        challenge,
        kind,
      )
      .toArray()[0];
    return row;
  }

  private newSession(credentialId: string): string {
    const token = b64u(crypto.getRandomValues(new Uint8Array(32)));
    this.sql.exec(
      "INSERT INTO sessions (token, credentialId, expiresAt) VALUES (?, ?, ?)",
      token,
      credentialId,
      Date.now() + SESSION_TTL_MS,
    );
    return token;
  }

  private async registerOptions(body: { userName?: unknown }, rpID: string) {
    const userName = typeof body.userName === "string" ? body.userName.trim() : "";
    if (userName.length < 1 || userName.length > 64) return err("bad_user_name", 400);
    const existing = this.sql
      .exec<CredentialRow>("SELECT * FROM credentials WHERE userName = ?", userName)
      .toArray();
    const userId = existing[0]?.userId ?? b64u(crypto.getRandomValues(new Uint8Array(16)));
    const options = await generateRegistrationOptions({
      rpName: RP_NAME,
      rpID,
      userName,
      userID: fromB64u(userId),
      attestationType: "none",
      excludeCredentials: existing.map((c) => ({ id: c.id, transports: JSON.parse(c.transports) as string[] })),
      authenticatorSelection: { residentKey: "required", requireResidentKey: true, userVerification: "required" },
    });
    this.purge();
    this.sql.exec(
      "INSERT INTO challenges (challenge, kind, userName, userId, expiresAt) VALUES (?, 'register', ?, ?, ?)",
      options.challenge,
      userName,
      userId,
      Date.now() + CHALLENGE_TTL_MS,
    );
    return json(options);
  }

  private async registerVerify(body: { response: RegistrationResponseJSON }, rpID: string, origin: string) {
    const response = body.response;
    if (!response?.response?.clientDataJSON) return err("bad_request", 400);
    if (carriesPrfResults(response)) return err("prf_output_must_not_be_sent", 400);
    const challenge = challengeOf(response);
    const pending = this.takeChallenge(challenge, "register");
    if (!pending?.userId || !pending.userName) return err("unknown_challenge", 400);
    const v = await verifyRegistrationResponse({
      response,
      expectedChallenge: challenge,
      expectedOrigin: origin,
      expectedRPID: rpID,
      requireUserVerification: true,
    });
    if (!v.verified) return err("verification_failed", 400);
    const info = v.registrationInfo;
    this.sql.exec(
      `INSERT INTO credentials (id, userId, userName, publicKey, counter, transports, backedUp, deviceType, aaguid, createdAt)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      info.credential.id,
      pending.userId,
      pending.userName,
      b64u(info.credential.publicKey),
      info.credential.counter,
      JSON.stringify(info.credential.transports ?? response.response.transports ?? []),
      info.credentialBackedUp ? 1 : 0,
      info.credentialDeviceType,
      info.aaguid,
      Date.now(),
    );
    return json({
      credentialId: info.credential.id,
      userId: pending.userId,
      userName: pending.userName,
      deviceType: info.credentialDeviceType,
      backedUp: info.credentialBackedUp,
      sessionToken: this.newSession(info.credential.id),
    });
  }

  private async loginOptions(rpID: string) {
    const options = await generateAuthenticationOptions({ rpID, allowCredentials: [], userVerification: "required" });
    this.purge();
    this.sql.exec(
      "INSERT INTO challenges (challenge, kind, expiresAt) VALUES (?, 'login', ?)",
      options.challenge,
      Date.now() + CHALLENGE_TTL_MS,
    );
    return json(options);
  }

  private async loginVerify(body: { response: AuthenticationResponseJSON }, rpID: string, origin: string) {
    const response = body.response;
    if (!response?.response?.clientDataJSON) return err("bad_request", 400);
    if (carriesPrfResults(response)) return err("prf_output_must_not_be_sent", 400);
    const challenge = challengeOf(response);
    if (!this.takeChallenge(challenge, "login")) return err("unknown_challenge", 400);
    const cred = this.sql.exec<CredentialRow>("SELECT * FROM credentials WHERE id = ?", response.id).toArray()[0];
    if (!cred) return err("unknown_credential", 404);
    if (response.response.userHandle && response.response.userHandle !== cred.userId) {
      return err("user_handle_mismatch", 400);
    }
    const v = await verifyAuthenticationResponse({
      response,
      expectedChallenge: challenge,
      expectedOrigin: origin,
      expectedRPID: rpID,
      requireUserVerification: true,
      credential: {
        id: cred.id,
        publicKey: fromB64u(cred.publicKey),
        counter: cred.counter,
        transports: JSON.parse(cred.transports) as string[],
      },
    });
    if (!v.verified) return err("verification_failed", 400);
    this.sql.exec("UPDATE credentials SET counter = ? WHERE id = ?", v.authenticationInfo.newCounter, cred.id);
    return json({
      credentialId: cred.id,
      userId: cred.userId,
      userName: cred.userName,
      wrapped: cred.wrapped,
      sessionToken: this.newSession(cred.id),
    });
  }

  private putWrapped(body: { sessionToken?: unknown; wrapped?: unknown }) {
    this.purge();
    if (typeof body.sessionToken !== "string" || typeof body.wrapped !== "string") return err("bad_request", 400);
    if (!WRAPPED_RE.test(body.wrapped)) return err("bad_wrapped_format", 400);
    const session = this.sql
      .exec<{ credentialId: string }>("SELECT credentialId FROM sessions WHERE token = ?", body.sessionToken)
      .toArray()[0];
    if (!session) return err("unauthorized", 401);
    // First write wins: overwriting would orphan the AMK every other device already unwrapped.
    const updated = this.sql
      .exec(
        "UPDATE credentials SET wrapped = ?, wrappedAt = ? WHERE id = ? AND wrapped IS NULL RETURNING id",
        body.wrapped,
        Date.now(),
        session.credentialId,
      )
      .toArray();
    if (updated.length === 0) return err("already_wrapped", 409);
    return json({ ok: true });
  }
}
