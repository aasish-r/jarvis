const UNIT_ALIASES: Record<string, string> = {
  g: "g",
  gram: "g",
  grams: "g",
  ml: "ml",
  milliliter: "ml",
  milliliters: "ml",
  tbsp: "tbsp",
  tablespoon: "tbsp",
  tablespoons: "tbsp",
  tsp: "tsp",
  teaspoon: "tsp",
  teaspoons: "tsp",
  cup: "cup",
  cups: "cup",
  c: "cup",
  piece: "piece",
  pieces: "piece",
  pc: "piece",
  bowl: "bowl",
  bowls: "bowl",
  slice: "slice",
  slices: "slice",
};

export interface ParsedAmount {
  qty: number;
  unit: string;
}

function parseQty(raw: string): number | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (trimmed.includes("/")) {
    const [a, b] = trimmed.split("/").map((s) => Number(s.trim()));
    if (!Number.isFinite(a) || !Number.isFinite(b) || b === 0) return null;
    return a / b;
  }
  const n = Number(trimmed);
  return Number.isFinite(n) ? n : null;
}

export function parseAmount(input: string): ParsedAmount | null {
  if (!input) return null;
  const cleaned = input.trim().toLowerCase();
  if (!cleaned) return null;

  // 200g  /  1.5cup (no space, optional)
  const stuck = cleaned.match(/^([0-9]+(?:\.[0-9]+)?)([a-z]+)(?:\s.*)?$/i);
  if (stuck) {
    const qty = parseQty(stuck[1]);
    const alias = UNIT_ALIASES[stuck[2]];
    if (qty !== null && alias) return { qty, unit: alias };
  }

  // "1/2 cup", "1 tbsp", "200 grams", "200 grams paneer"
  const spaced = cleaned.match(/^([0-9./]+)\s+([a-z]+)(?:\s.*)?$/);
  if (spaced) {
    const qty = parseQty(spaced[1]);
    const alias = UNIT_ALIASES[spaced[2]];
    if (qty !== null && alias) return { qty, unit: alias };
  }

  // bare number — heuristic: ≤10 → piece, >10 → g
  const bare = cleaned.match(/^([0-9]+(?:\.[0-9]+)?)$/);
  if (bare) {
    const qty = parseQty(bare[1]);
    if (qty === null) return null;
    return { qty, unit: qty <= 10 ? "piece" : "g" };
  }

  return null;
}

export function formatAmount(qty: number, unit: string): string {
  if (unit === "g" || unit === "ml") return `${qty}${unit}`;
  if (unit === "piece") return `${qty} ${qty === 1 ? "piece" : "pieces"}`;
  return `${qty} ${unit}`;
}
