export type ClassValue = string | false | null | undefined;

/**
 * Join conditional className fragments. Deliberately dependency-free: there is
 * no tailwind-merge, so callers must not pass conflicting utilities. Prefer a
 * primitive prop over overriding a primitive's class.
 */
export function cn(...parts: ClassValue[]): string {
  return parts.filter(Boolean).join(" ");
}
