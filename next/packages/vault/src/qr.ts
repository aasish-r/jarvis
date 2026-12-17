// A small QR encoder for the keep link: byte mode, error correction level M, versions 1 to 10
// (up to 213 bytes). Made here so the code never passes through anyone else's library or server.
// Follows ISO/IEC 18004; the structure mirrors Project Nayuki's well-known reference encoder.

export interface QrOptions {
  /** Smallest version to use. For tests. */
  minVersion?: number;
  /** Force one of the eight masks instead of choosing the best. For tests. */
  mask?: number;
}

const MAX_VERSION = 10;
// Level M, by version 1–10: error correction bytes per block, and number of blocks.
const EC_PER_BLOCK = [10, 16, 26, 18, 24, 16, 18, 22, 22, 26];
const BLOCKS = [1, 1, 1, 2, 2, 4, 4, 4, 5, 5];
const FORMAT_M = 0; // the two format bits for level M

/** Modules in the symbol that carry data and error correction, after every fixed pattern. */
function rawModules(v: number): number {
  let n = (16 * v + 128) * v + 64;
  if (v >= 2) {
    const align = Math.floor(v / 7) + 2;
    n -= (25 * align - 10) * align - 55;
    if (v >= 7) n -= 36;
  }
  return n;
}
const totalCodewords = (v: number) => Math.floor(rawModules(v) / 8);
const dataCodewords = (v: number) => totalCodewords(v) - (EC_PER_BLOCK[v - 1] as number) * (BLOCKS[v - 1] as number);

function alignmentPositions(v: number): number[] {
  if (v === 1) return [];
  const count = Math.floor(v / 7) + 2;
  const size = v * 4 + 17;
  const step = Math.ceil((v * 4 + 4) / (count * 2 - 2)) * 2;
  const out = [6];
  for (let pos = size - 7; out.length < count; pos -= step) out.splice(1, 0, pos);
  return out;
}

// Reed–Solomon over GF(2^8) with the QR polynomial x^8 + x^4 + x^3 + x^2 + 1.
function gfMul(x: number, y: number): number {
  let z = 0;
  for (let i = 7; i >= 0; i--) {
    z = (z << 1) ^ ((z >>> 7) * 0x11d);
    z ^= ((y >>> i) & 1) * x;
  }
  return z & 0xff;
}

function rsDivisor(degree: number): number[] {
  const out = new Array<number>(degree).fill(0);
  out[degree - 1] = 1;
  let root = 1;
  for (let i = 0; i < degree; i++) {
    for (let j = 0; j < degree; j++) {
      out[j] = gfMul(out[j] as number, root);
      if (j + 1 < degree) out[j] = (out[j] as number) ^ (out[j + 1] as number);
    }
    root = gfMul(root, 0x02);
  }
  return out;
}

export function rsRemainder(data: number[], degree: number): number[] {
  const divisor = rsDivisor(degree);
  const out = new Array<number>(degree).fill(0);
  for (const b of data) {
    const factor = b ^ (out.shift() as number);
    out.push(0);
    for (let i = 0; i < degree; i++) out[i] = (out[i] as number) ^ gfMul(divisor[i] as number, factor);
  }
  return out;
}

function codewords(bytes: Uint8Array, v: number): number[] {
  const bits: number[] = [];
  const put = (value: number, n: number) => {
    for (let i = n - 1; i >= 0; i--) bits.push((value >>> i) & 1);
  };
  put(0b0100, 4); // byte mode
  put(bytes.length, v < 10 ? 8 : 16);
  for (const b of bytes) put(b, 8);
  const capacity = dataCodewords(v) * 8;
  put(0, Math.min(4, capacity - bits.length));
  put(0, (8 - (bits.length % 8)) % 8);
  for (let pad = 0xec; bits.length < capacity; pad ^= 0xec ^ 0x11) put(pad, 8);
  const data: number[] = [];
  for (let i = 0; i < bits.length; i += 8) data.push(bits.slice(i, i + 8).reduce((a, b) => (a << 1) | b, 0));

  // Split into blocks, add error correction to each, then interleave.
  const blocks = BLOCKS[v - 1] as number;
  const ec = EC_PER_BLOCK[v - 1] as number;
  const total = totalCodewords(v);
  const shortLen = Math.floor(total / blocks);
  const shortCount = blocks - (total % blocks);
  const parts: { data: number[]; ec: number[] }[] = [];
  for (let i = 0, k = 0; i < blocks; i++) {
    const len = shortLen - ec + (i < shortCount ? 0 : 1);
    const d = data.slice(k, k + len);
    k += len;
    parts.push({ data: d, ec: rsRemainder(d, ec) });
  }
  const out: number[] = [];
  for (let i = 0; i <= shortLen - ec; i++) for (const p of parts) if (i < p.data.length) out.push(p.data[i] as number);
  for (let i = 0; i < ec; i++) for (const p of parts) out.push(p.ec[i] as number);
  return out;
}

export function formatBits(mask: number): number {
  const data = (FORMAT_M << 3) | mask;
  let rem = data;
  for (let i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >>> 9) * 0x537);
  return ((data << 10) | rem) ^ 0x5412;
}

export function versionBits(v: number): number {
  let rem = v;
  for (let i = 0; i < 12; i++) rem = (rem << 1) ^ ((rem >>> 11) * 0x1f25);
  return (v << 12) | rem;
}

const MASKS: ((x: number, y: number) => boolean)[] = [
  (x, y) => (x + y) % 2 === 0,
  (_x, y) => y % 2 === 0,
  (x) => x % 3 === 0,
  (x, y) => (x + y) % 3 === 0,
  (x, y) => (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0,
  (x, y) => ((x * y) % 2) + ((x * y) % 3) === 0,
  (x, y) => (((x * y) % 2) + ((x * y) % 3)) % 2 === 0,
  (x, y) => (((x + y) % 2) + ((x * y) % 3)) % 2 === 0,
];
export const maskAt = (mask: number, x: number, y: number): boolean =>
  (MASKS[mask] as (x: number, y: number) => boolean)(x, y);

interface Grid {
  size: number;
  dark: boolean[][];
  fixed: boolean[][];
}

function set(g: Grid, x: number, y: number, dark: boolean) {
  (g.dark[y] as boolean[])[x] = dark;
  (g.fixed[y] as boolean[])[x] = true;
}

function drawFormat(g: Grid, mask: number) {
  const bits = formatBits(mask);
  const bit = (i: number) => ((bits >>> i) & 1) === 1;
  for (let i = 0; i <= 5; i++) set(g, 8, i, bit(i));
  set(g, 8, 7, bit(6));
  set(g, 8, 8, bit(7));
  set(g, 7, 8, bit(8));
  for (let i = 9; i < 15; i++) set(g, 14 - i, 8, bit(i));
  for (let i = 0; i < 8; i++) set(g, g.size - 1 - i, 8, bit(i));
  for (let i = 8; i < 15; i++) set(g, 8, g.size - 15 + i, bit(i));
  set(g, 8, g.size - 8, true); // the one module that is always dark
}

function drawFixed(g: Grid, v: number) {
  const { size } = g;
  for (let i = 0; i < size; i++) {
    set(g, 6, i, i % 2 === 0);
    set(g, i, 6, i % 2 === 0);
  }
  for (const [cx, cy] of [
    [3, 3],
    [size - 4, 3],
    [3, size - 4],
  ] as const) {
    for (let dy = -4; dy <= 4; dy++) {
      for (let dx = -4; dx <= 4; dx++) {
        const x = cx + dx;
        const y = cy + dy;
        const d = Math.max(Math.abs(dx), Math.abs(dy));
        if (x >= 0 && x < size && y >= 0 && y < size) set(g, x, y, d !== 2 && d !== 4);
      }
    }
  }
  const pos = alignmentPositions(v);
  const last = pos.length - 1;
  pos.forEach((px, i) => {
    pos.forEach((py, j) => {
      if ((i === 0 && j === 0) || (i === 0 && j === last) || (i === last && j === 0)) return;
      for (let dy = -2; dy <= 2; dy++) {
        for (let dx = -2; dx <= 2; dx++) set(g, px + dx, py + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
      }
    });
  });
  drawFormat(g, 0); // reserves the format areas; redrawn once the mask is chosen
  if (v >= 7) {
    const bits = versionBits(v);
    for (let i = 0; i < 18; i++) {
      const dark = ((bits >>> i) & 1) === 1;
      const a = size - 11 + (i % 3);
      const b = Math.floor(i / 3);
      set(g, a, b, dark);
      set(g, b, a, dark);
    }
  }
}

/** Data modules in the order they are filled: two columns at a time, right to left, snaking up and down. */
export function dataOrder(size: number, fixed: boolean[][]): [number, number][] {
  const out: [number, number][] = [];
  for (let right = size - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    const upward = ((right + 1) & 2) === 0;
    for (let vert = 0; vert < size; vert++) {
      for (let j = 0; j < 2; j++) {
        const x = right - j;
        const y = upward ? size - 1 - vert : vert;
        if (!fixed[y]?.[x]) out.push([x, y]);
      }
    }
  }
  return out;
}

function penalty(dark: boolean[][]): number {
  const size = dark.length;
  let score = 0;
  const at = (x: number, y: number) => (dark[y] as boolean[])[x] as boolean;
  const lines: boolean[][] = [];
  for (let i = 0; i < size; i++) {
    lines.push(dark[i] as boolean[]);
    lines.push(dark.map((row) => row[i] as boolean));
  }
  for (const line of lines) {
    // Runs of five or more of one colour.
    let run = 1;
    for (let i = 1; i <= size; i++) {
      if (i < size && line[i] === line[i - 1]) run++;
      else {
        if (run >= 5) score += 3 + (run - 5);
        run = 1;
      }
    }
    // Shapes that look like a finder: dark-light-dark×3-light-dark with four light on one side.
    for (let i = 0; i + 7 <= size; i++) {
      const p = [true, false, true, true, true, false, true];
      if (!p.every((d, k) => line[i + k] === d)) continue;
      const lightBefore = [1, 2, 3, 4].every((k) => i - k < 0 || !line[i - k]);
      const lightAfter = [0, 1, 2, 3].every((k) => i + 7 + k >= size || !line[i + 7 + k]);
      if (lightBefore || lightAfter) score += 40;
    }
  }
  let count = 0;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      if (at(x, y)) count++;
      if (x + 1 < size && y + 1 < size) {
        const c = at(x, y);
        if (c === at(x + 1, y) && c === at(x, y + 1) && c === at(x + 1, y + 1)) score += 3;
      }
    }
  }
  const total = size * size;
  score += (Math.ceil(Math.abs(count * 20 - total * 10) / total) - 1) * 10;
  return score;
}

/** The QR symbol for `text`, row by row, `true` for a dark module. No quiet zone: leave four modules around it. */
export function qr(text: string, opts: QrOptions = {}): boolean[][] {
  const bytes = new TextEncoder().encode(text);
  let v = Math.max(1, opts.minVersion ?? 1);
  while (v <= MAX_VERSION && 4 + (v < 10 ? 8 : 16) + bytes.length * 8 > dataCodewords(v) * 8) v++;
  if (v > MAX_VERSION) throw new Error("too long for a QR code here");
  const size = v * 4 + 17;
  const g: Grid = {
    size,
    dark: Array.from({ length: size }, () => new Array<boolean>(size).fill(false)),
    fixed: Array.from({ length: size }, () => new Array<boolean>(size).fill(false)),
  };
  drawFixed(g, v);
  const words = codewords(bytes, v);
  const order = dataOrder(size, g.fixed);
  order.forEach(([x, y], i) => {
    const w = words[i >> 3];
    (g.dark[y] as boolean[])[x] = w !== undefined && ((w >>> (7 - (i & 7))) & 1) === 1;
  });

  const masked = (mask: number): boolean[][] => {
    const m: Grid = { size, dark: g.dark.map((r) => [...r]), fixed: g.fixed.map((r) => [...r]) };
    for (const [x, y] of order) if (maskAt(mask, x, y)) (m.dark[y] as boolean[])[x] = !(m.dark[y] as boolean[])[x];
    drawFormat(m, mask);
    return m.dark;
  };
  if (opts.mask !== undefined) return masked(opts.mask);
  let best: boolean[][] = [];
  let bestScore = Number.POSITIVE_INFINITY;
  for (let mask = 0; mask < 8; mask++) {
    const m = masked(mask);
    const s = penalty(m);
    if (s < bestScore) {
      best = m;
      bestScore = s;
    }
  }
  return best;
}

/** The symbol as an SVG path, one unit per module, with a four-module quiet zone. Draw it with `viewBox="0 0 n n"`. */
export function qrPath(matrix: boolean[][]): { d: string; size: number } {
  const parts: string[] = [];
  matrix.forEach((row, y) => {
    row.forEach((dark, x) => {
      if (dark) parts.push(`M${x + 4} ${y + 4}h1v1h-1z`);
    });
  });
  return { d: parts.join(""), size: matrix.length + 8 };
}
