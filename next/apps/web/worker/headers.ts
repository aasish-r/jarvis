// The browser enforces the privacy promise: this page can talk to us and to Google's read APIs, and nobody else.
export const CONNECT = ["'self'", "https://gmail.googleapis.com", "https://www.googleapis.com"];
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
