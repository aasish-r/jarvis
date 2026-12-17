// Connecting Google with no Google script on the page: a full-page trip to Google's consent screen and back.
// The key comes back in the address fragment, which never reaches any server. It is taken out of the address
// at once and kept in this tab's memory only: never in storage, never sent to us.

export type Want = "mail" | "calendar";

const SCOPES: Record<Want, string> = {
  mail: "https://www.googleapis.com/auth/gmail.readonly",
  calendar: "https://www.googleapis.com/auth/calendar.events.readonly",
};
const AUTH = "https://accounts.google.com/o/oauth2/v2/auth";
const STATE_KEY = "jarvis.google.state";
/** Where a person removes Jarvis's access. The page can't call Google's revoke address: its policy forbids it. */
export const REMOVE_ACCESS = "https://myaccount.google.com/connections";

interface Held {
  token: string;
  until: number;
  wants: Want[];
}
let held: Held | null = null;

export interface Env {
  location: Pick<Location, "hash" | "pathname" | "search" | "origin" | "assign">;
  history: Pick<History, "replaceState">;
  storage: Pick<Storage, "getItem" | "setItem" | "removeItem">;
  now: () => number;
  random: (n: number) => Uint8Array;
}
const browser = (): Env => ({
  location: window.location,
  history: window.history,
  storage: window.sessionStorage,
  now: () => Date.now(),
  random: (n) => crypto.getRandomValues(new Uint8Array(n)),
});

const clientIdFromEnv = (): string => (import.meta.env?.VITE_GOOGLE_CLIENT_ID as string | undefined) ?? "";

/** The consent address. Pure, so it can be checked. */
export function authUrl(o: {
  clientId: string;
  redirectUri: string;
  state: string;
  wants: Want[];
  hint?: string;
}): string {
  const p = new URLSearchParams({
    client_id: o.clientId,
    redirect_uri: o.redirectUri,
    response_type: "token",
    scope: o.wants.map((w) => SCOPES[w]).join(" "),
    state: o.state,
    include_granted_scopes: "false",
  });
  if (o.hint) p.set("login_hint", o.hint);
  return `${AUTH}?${p.toString()}`;
}

/** Leave for Google's consent screen. Comes back to this same page, where `finish()` picks up the key. */
export function connect(
  opts: { wants?: Want[]; clientId?: string; redirectUri?: string } = {},
  env: Env = browser(),
): void {
  const clientId = opts.clientId ?? clientIdFromEnv();
  if (!clientId) throw new Error("No Google client id is set (VITE_GOOGLE_CLIENT_ID).");
  const state = Array.from(env.random(16), (b) => b.toString(16).padStart(2, "0")).join("");
  // Session storage holds only this one-time check, and only until Google sends the person back.
  env.storage.setItem(STATE_KEY, state);
  const redirectUri = opts.redirectUri ?? `${env.location.origin}${env.location.pathname}`;
  env.location.assign(authUrl({ clientId, redirectUri, state, wants: opts.wants ?? ["mail", "calendar"] }));
}

export type Finished =
  { ok: true; wants: Want[] } | { ok: false; why: "refused" | "mismatch" | "broken"; words: string };

/**
 * On return from Google: take the key out of the address before anything else runs, check the one-time state,
 * and keep the key in memory. Null when this page load is not a return from Google.
 */
export function finish(env: Env = browser()): Finished | null {
  const hash = env.location.hash.replace(/^#/, "");
  if (!/(?:^|&)(?:access_token|error)=/.test(hash)) return null;
  // Out of the address and out of history at once, so it can't be bookmarked, shared or read later.
  env.history.replaceState(null, "", `${env.location.pathname}${env.location.search}`);
  const p = new URLSearchParams(hash);
  const expected = env.storage.getItem(STATE_KEY);
  env.storage.removeItem(STATE_KEY);
  if (!expected || p.get("state") !== expected) {
    return {
      ok: false,
      why: "mismatch",
      words: "That sign-in didn’t start here, so I ignored it. Try connecting again.",
    };
  }
  if (p.get("error")) {
    return { ok: false, why: "refused", words: "Google didn’t give access, so nothing was read." };
  }
  const token = p.get("access_token");
  const seconds = Number(p.get("expires_in") ?? "0");
  if (!token || !(seconds > 0))
    return { ok: false, why: "broken", words: "Google’s answer was incomplete. Try again." };
  const scope = p.get("scope") ?? "";
  const wants = (Object.keys(SCOPES) as Want[]).filter((w) => scope.split(/\s+/).includes(SCOPES[w]));
  held = { token, until: env.now() + seconds * 1000 - 60_000, wants };
  return { ok: true, wants };
}

/** The key, while it is still good. Null means connect again. */
export function token(now: number = Date.now()): string | null {
  if (!held) return null;
  if (now >= held.until) {
    held = null;
    return null;
  }
  return held.token;
}

/** What the person let Jarvis read. A person can untick either on Google's screen. */
export const granted = (): Want[] => held?.wants ?? [];

/** Forget the key. Revoking it needs an address this page may not call, so the person is told where to do it. */
export function disconnect(): { where: string; words: string } {
  held = null;
  return {
    where: REMOVE_ACCESS,
    words:
      "I’ve forgotten the key in this tab. Google still lists Jarvis as allowed until you remove it under “Third-party apps & services”.",
  };
}

/** Why reading stopped: the key expired, Google refused, or Google kept failing. */
export type GoogleError = Error & { why: "expired" | "denied" | "failed" };
export const googleError = (why: GoogleError["why"], message: string): GoogleError =>
  Object.assign(new Error(message), { why });
export const isGoogleError = (e: unknown): e is GoogleError => e instanceof Error && "why" in e;

/** Called by the readers when Google says the key is no good: it is forgotten at once. */
export function forget(): void {
  held = null;
}
