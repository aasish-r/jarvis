import { describe, expect, it } from "vitest";
import { formatBits, maskAt, qr, qrPath, rsRemainder, versionBits } from "../src/qr.ts";
import fixtures from "./qr-fixtures.json";

// Matrices made once by an independent encoder (Python's `qrcode`, byte mode, level M, mask forced).
const asRows = (m: boolean[][]) => m.map((r) => r.map((d) => (d ? "1" : "0")).join(""));

// A decoder written apart from the encoder: it finds the fixed patterns itself, reads the format,
// unmasks, reads the codewords, checks every block's error correction and parses byte mode.
const M_BLOCKS: Record<number, { ec: number; blocks: number }> = {
  1: { ec: 10, blocks: 1 },
  2: { ec: 16, blocks: 1 },
  3: { ec: 26, blocks: 1 },
  4: { ec: 18, blocks: 2 },
  5: { ec: 24, blocks: 2 },
  6: { ec: 16, blocks: 4 },
  7: { ec: 18, blocks: 4 },
  8: { ec: 22, blocks: 4 },
  9: { ec: 22, blocks: 5 },
  10: { ec: 26, blocks: 5 },
};
const ALIGN: Record<number, number[]> = {
  1: [],
  2: [6, 18],
  3: [6, 22],
  4: [6, 26],
  5: [6, 30],
  6: [6, 34],
  7: [6, 22, 38],
  8: [6, 24, 42],
  9: [6, 26, 46],
  10: [6, 28, 50],
};
const FORMAT_M = [
  "101010000010010",
  "101000100100101",
  "101111001111100",
  "101101101001011",
  "100010111111001",
  "100000011001110",
  "100111110010111",
  "100101010100000",
];

function decode(m: boolean[][]): string {
  const size = m.length;
  const v = (size - 17) / 4;
  const fixed = Array.from({ length: size }, () => new Array<boolean>(size).fill(false));
  const mark = (x: number, y: number) => {
    if (x >= 0 && y >= 0 && x < size && y < size) (fixed[y] as boolean[])[x] = true;
  };
  for (let i = 0; i < size; i++) {
    mark(6, i);
    mark(i, 6);
  }
  // Finders with their separators, and the format areas beside them.
  for (let a = 0; a < 9; a++) {
    for (let b = 0; b < 9; b++) {
      mark(a, b);
      if (b < 8) mark(size - 1 - b, a);
      if (b < 8) mark(a, size - 1 - b);
    }
  }
  const pos = ALIGN[v] as number[];
  for (const ax of pos) {
    for (const ay of pos) {
      const nearFinder = (ax < 10 && ay < 10) || (ax < 10 && ay > size - 10) || (ax > size - 10 && ay < 10);
      if (nearFinder) continue;
      for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) mark(ax + dx, ay + dy);
    }
  }
  if (v >= 7) {
    for (let a = 0; a < 6; a++) {
      for (let b = size - 11; b < size - 8; b++) {
        mark(a, b);
        mark(b, a);
      }
    }
  }
  // Format, first copy: column 8 rows 0–5, 7, 8; row 8 columns 7, 5–0.
  const at = (x: number, y: number) => (m[y] as boolean[])[x] as boolean;
  const fmtPos: [number, number][] = [
    [8, 0],
    [8, 1],
    [8, 2],
    [8, 3],
    [8, 4],
    [8, 5],
    [8, 7],
    [8, 8],
    [7, 8],
    [5, 8],
    [4, 8],
    [3, 8],
    [2, 8],
    [1, 8],
    [0, 8],
  ];
  let fmt = 0;
  fmtPos.forEach(([x, y], i) => {
    if (at(x, y)) fmt |= 1 << i;
  });
  const fmtString = fmt.toString(2).padStart(15, "0");
  const mask = FORMAT_M.indexOf(fmtString);
  if (mask < 0) throw new Error(`format ${fmtString} is not level M`);
  let second = 0;
  for (let i = 0; i < 8; i++) if (at(size - 1 - i, 8)) second |= 1 << i;
  for (let i = 8; i < 15; i++) if (at(8, size - 15 + i)) second |= 1 << i;
  if (second !== fmt) throw new Error("format copies differ");
  if (!at(8, size - 8)) throw new Error("dark module missing");

  const bits: number[] = [];
  for (let right = size - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (let vert = 0; vert < size; vert++) {
      for (let j = 0; j < 2; j++) {
        const x = right - j;
        const y = ((right + 1) & 2) === 0 ? size - 1 - vert : vert;
        if ((fixed[y] as boolean[])[x]) continue;
        bits.push(Number(at(x, y) !== maskAt(mask, x, y)));
      }
    }
  }
  const words: number[] = [];
  for (let i = 0; i + 8 <= bits.length; i += 8) words.push(bits.slice(i, i + 8).reduce((a, b) => (a << 1) | b, 0));
  const { ec, blocks } = M_BLOCKS[v] as { ec: number; blocks: number };
  const shortLen = Math.floor(words.length / blocks);
  const shortCount = blocks - (words.length % blocks);
  const lens = Array.from({ length: blocks }, (_, i) => shortLen - ec + (i < shortCount ? 0 : 1));
  const dataBlocks: number[][] = lens.map(() => []);
  let k = 0;
  for (let i = 0; i < Math.max(...lens); i++) {
    for (let b = 0; b < blocks; b++)
      if (i < (lens[b] as number)) (dataBlocks[b] as number[]).push(words[k++] as number);
  }
  const ecBlocks: number[][] = lens.map(() => []);
  for (let i = 0; i < ec; i++) for (let b = 0; b < blocks; b++) (ecBlocks[b] as number[]).push(words[k++] as number);
  dataBlocks.forEach((d, b) => {
    expect(rsRemainder(d, ec)).toEqual(ecBlocks[b]);
  });
  const data = dataBlocks.flat();
  const stream = data.flatMap((w) => Array.from({ length: 8 }, (_, i) => (w >>> (7 - i)) & 1));
  const read = (from: number, n: number) => stream.slice(from, from + n).reduce((a, b) => (a << 1) | b, 0);
  if (read(0, 4) !== 0b0100) throw new Error("not byte mode");
  const countBits = v < 10 ? 8 : 16;
  const count = read(4, countBits);
  const bytes = Uint8Array.from({ length: count }, (_, i) => read(4 + countBits + i * 8, 8));
  return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
}

describe("qr", () => {
  it("matches an independent encoder module for module", () => {
    for (const f of fixtures) {
      expect(asRows(qr(f.text, { minVersion: f.version, mask: f.mask }))).toEqual(f.rows);
    }
  });

  it("writes the format and version words from the standard's tables", () => {
    FORMAT_M.forEach((s, mask) => {
      expect(formatBits(mask).toString(2).padStart(15, "0")).toBe(s);
    });
    expect(versionBits(7).toString(2).padStart(18, "0")).toBe("000111110010010100");
    expect(versionBits(10).toString(2).padStart(18, "0")).toBe("001010010011010011");
  });

  it("decodes back to the same text at every length it accepts, with the mask it picks", () => {
    const link = "https://jarvis-next.example.workers.dev/#keep=";
    for (let n = 0; n <= 213; n += 7) {
      const text = (link + "7K3MQX9PA2B4C6D8EFGHJKMN0PQRSTVW1Z2Y".repeat(6)).slice(0, n); // pragma: allowlist secret
      expect(decode(qr(text))).toBe(text);
    }
    expect(decode(qr("Meera’s keep ✓"))).toBe("Meera’s keep ✓");
  });

  it("uses the smallest version that fits and refuses what can't", () => {
    expect(qr("a".repeat(14)).length).toBe(21);
    expect(qr("a".repeat(15)).length).toBe(25);
    expect(qr("a".repeat(84)).length).toBe(37);
    expect(() => qr("a".repeat(214))).toThrow();
  });

  it("draws an SVG path with a quiet zone", () => {
    const m = qr("Meera");
    const { d, size } = qrPath(m);
    expect(size).toBe(29);
    expect(d.startsWith("M4 4h1v1h-1z")).toBe(true);
    expect(d.split("z").length - 1).toBe(m.flat().filter(Boolean).length);
  });
});
