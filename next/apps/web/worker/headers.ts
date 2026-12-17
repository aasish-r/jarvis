// The browser holds the page to this: it can talk to us and to the exact Google addresses it reads mail and
// calendars from, and nowhere else. A source ending in "/" covers what is under it; without, only that address.
// A content policy can't tell a read from a write at the same address, so a script that got onto the page could
// still write there with a key of its own: that is why the page runs no script but ours (`script-src 'self'`).
export const CONNECT = [
  "'self'",
  "https://www.googleapis.com/calendar/v3/calendars/primary/events",
  "https://gmail.googleapis.com/gmail/v1/users/me/messages",
  "https://gmail.googleapis.com/gmail/v1/users/me/messages/",
];
/** Whether `connect-src` lets the page fetch this address, by the browser's rule for a source with a path. */
export function connects(address: string): boolean {
  const u = new URL(address);
  return CONNECT.some((src) => {
    if (!src.startsWith("https://")) return false;
    const s = new URL(src);
    if (s.origin !== u.origin) return false;
    return s.pathname.endsWith("/") ? u.pathname.startsWith(s.pathname) : u.pathname === s.pathname;
  });
}

export const CSP = [
  "default-src 'none'",
  "script-src 'self'",
  "style-src 'self'",
  "font-src 'self'",
  "img-src 'self' data: blob:",
  "manifest-src 'self'",
  "worker-src 'self'",
  `connect-src ${CONNECT.join(" ")}`,
  "form-action 'none'",
  "frame-ancestors 'none'",
  "base-uri 'none'",
  "require-trusted-types-for 'script'",
].join("; ");

export function secure(res: Response): Response {
  const out = new Response(res.body, res);
  out.headers.set("content-security-policy", CSP);
  out.headers.set("strict-transport-security", "max-age=31536000");
  out.headers.set("x-content-type-options", "nosniff");
  out.headers.set("referrer-policy", "no-referrer");
  out.headers.set("cross-origin-opener-policy", "same-origin");
  out.headers.set("permissions-policy", "camera=(self), microphone=(), geolocation=(), payment=()");
  return out;
}
