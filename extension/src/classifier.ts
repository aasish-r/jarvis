// Domain extraction + allowlist matching.
//
// The server is the source of truth for which domains are tracked. The
// extension only filters URLs through whatever allowlist the server last
// returned via /config.

/**
 * Extract a normalized hostname from a URL string. Returns null for chrome://,
 * about:, file://, javascript:, blank, or anything that doesn't parse.
 *
 * Normalization:
 *  - lowercase
 *  - strip leading "www."
 */
export function extractDomain(rawUrl: string | undefined): string | null {
  if (!rawUrl) return null;
  let parsed: URL;
  try {
    parsed = new URL(rawUrl);
  } catch {
    return null;
  }
  const protocol = parsed.protocol.toLowerCase();
  if (
    protocol !== "http:" &&
    protocol !== "https:" &&
    protocol !== "ftp:"
  ) {
    return null;
  }
  let host = parsed.hostname.toLowerCase();
  if (!host) return null;
  if (host.startsWith("www.")) {
    host = host.slice(4);
  }
  return host;
}

/**
 * True if `domain` matches any entry in `allowlist`. We match exact-or-suffix
 * so "x.com" in the allowlist matches "x.com" and "mobile.x.com".
 */
export function isAllowed(
  domain: string | null,
  allowlist: readonly string[],
): boolean {
  if (!domain) return false;
  for (const entry of allowlist) {
    const e = entry.toLowerCase();
    if (domain === e || domain.endsWith(`.${e}`)) {
      return true;
    }
  }
  return false;
}
