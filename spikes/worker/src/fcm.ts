// FCM HTTP v1 sender: RS256 service-account JWT signed with Web Crypto, exchanged for an OAuth
// access token, then a data-only high-priority message. The message carries no content.
import { b64uEncode } from "./crypto";

export interface ServiceAccount {
  project_id: string;
  client_email: string;
  private_key: string; // PKCS#8 PEM
  token_uri?: string;
}

const TOKEN_URL = "https://oauth2.googleapis.com/token";
const SCOPE = "https://www.googleapis.com/auth/firebase.messaging";
const enc = new TextEncoder();

export function parseServiceAccount(json: string | undefined): ServiceAccount | null {
  if (!json) return null;
  try {
    const sa = JSON.parse(json) as ServiceAccount;
    if (!sa.project_id || !sa.client_email || !sa.private_key) return null;
    return sa;
  } catch {
    return null;
  }
}

function pemToPkcs8(pem: string): Uint8Array {
  const body = pem
    .replace(/-----BEGIN PRIVATE KEY-----/, "") // pragma: allowlist secret
    .replace(/-----END PRIVATE KEY-----/, "")
    .replace(/\s+/g, "");
  const bin = atob(body);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export async function signServiceAccountJwt(sa: ServiceAccount, nowMs: number): Promise<string> {
  const iat = Math.floor(nowMs / 1000);
  const header = { alg: "RS256", typ: "JWT" };
  const claims = { iss: sa.client_email, scope: SCOPE, aud: sa.token_uri ?? TOKEN_URL, iat, exp: iat + 3600 };
  const signingInput =
    b64uEncode(enc.encode(JSON.stringify(header))) + "." + b64uEncode(enc.encode(JSON.stringify(claims)));
  const key = await crypto.subtle.importKey(
    "pkcs8",
    pemToPkcs8(sa.private_key),
    { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const sig = await crypto.subtle.sign("RSASSA-PKCS1-v1_5", key, enc.encode(signingInput));
  return signingInput + "." + b64uEncode(new Uint8Array(sig));
}

export type SendResult = { deviceId: string; status: number };

export class FcmSender {
  private token: { value: string; exp: number } | null = null;

  constructor(
    private sa: ServiceAccount,
    private fetchImpl: typeof fetch = (...a) => fetch(...a),
  ) {}

  private async accessToken(nowMs: number): Promise<string> {
    if (this.token && this.token.exp - 60_000 > nowMs) return this.token.value;
    const assertion = await signServiceAccountJwt(this.sa, nowMs);
    const res = await this.fetchImpl(this.sa.token_uri ?? TOKEN_URL, {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer", assertion }).toString(),
    });
    if (!res.ok) throw new Error(`fcm-oauth-${res.status}`);
    const j = (await res.json()) as { access_token: string; expires_in?: number };
    this.token = { value: j.access_token, exp: nowMs + (j.expires_in ?? 3600) * 1000 };
    return j.access_token;
  }

  /** Sends {"type":"jobs-ready"} to each token. One message per device. */
  async sendJobsReady(targets: { deviceId: string; fcmToken: string }[], nowMs: number): Promise<SendResult[]> {
    if (targets.length === 0) return [];
    const access = await this.accessToken(nowMs);
    const url = `https://fcm.googleapis.com/v1/projects/${encodeURIComponent(this.sa.project_id)}/messages:send`;
    return Promise.all(
      targets.map(async (t) => {
        const res = await this.fetchImpl(url, {
          method: "POST",
          headers: { authorization: `Bearer ${access}`, "content-type": "application/json" },
          body: JSON.stringify({
            message: { token: t.fcmToken, data: { type: "jobs-ready" }, android: { priority: "high" } },
          }),
        });
        return { deviceId: t.deviceId, status: res.status };
      }),
    );
  }
}
