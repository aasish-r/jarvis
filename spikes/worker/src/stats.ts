/** Nearest-rank percentiles. Empty input gives nulls. */
export function percentiles(values: number[]): { p50: number | null; p90: number | null; max: number | null; n: number } {
  if (values.length === 0) return { p50: null, p90: null, max: null, n: 0 };
  const s = [...values].sort((a, b) => a - b);
  const rank = (p: number) => s[Math.max(0, Math.ceil((p / 100) * s.length) - 1)]!;
  return { p50: rank(50), p90: rank(90), max: s[s.length - 1]!, n: s.length };
}
