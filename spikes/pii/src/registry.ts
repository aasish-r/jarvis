// Per-user people registry: third-party names and individual payees, matched
// case-insensitively on alias with a small Aho-Corasick automaton.

export type EntityKind = "person" | "payee";

export interface Entity {
  /** Stable id from the user's data (e.g. a contact row id). The vault is keyed by this. */
  id: string;
  kind: EntityKind;
  /** First alias is the display name restored into replies. */
  aliases: string[];
  /** Optional relation shown to the model, e.g. "friend", "sister". Lower-case word. */
  relation?: string;
}

export interface RegistryInput {
  entities: Entity[];
  /** Words never masked even if an alias collides: brands, the user's own first name. */
  keepInClear?: string[];
}

export interface NameHit {
  entityId: string;
  start: number;
  end: number;
}

interface Node {
  next: Map<string, number>;
  fail: number;
  /** alias lengths ending here, with their entity ids */
  out: { len: number; entityId: string }[];
}

const isAlnum = (c: string | undefined) => c !== undefined && /[\p{L}\p{N}]/u.test(c);

export class PeopleRegistry {
  readonly entities: ReadonlyMap<string, Entity>;
  /** Stable per-user placeholder index for each entity, by registry order and kind. */
  readonly index: ReadonlyMap<string, number>;
  private nodes: Node[] = [{ next: new Map(), fail: 0, out: [] }];

  constructor(input: RegistryInput) {
    const keep = new Set((input.keepInClear ?? []).map((k) => k.toLowerCase()));
    const entities = new Map<string, Entity>();
    const index = new Map<string, number>();
    const counters: Record<EntityKind, number> = { person: 0, payee: 0 };
    for (const e of input.entities) {
      entities.set(e.id, e);
      index.set(e.id, ++counters[e.kind]);
      for (const alias of e.aliases) {
        const a = alias.trim().toLowerCase().replace(/\s+/g, " ");
        if (a.length < 2 || keep.has(a)) continue;
        this.insert(a, e.id);
      }
    }
    this.entities = entities;
    this.index = index;
    this.build();
  }

  private insert(word: string, entityId: string) {
    let s = 0;
    for (const ch of word) {
      let n = this.nodes[s]!.next.get(ch);
      if (n === undefined) {
        n = this.nodes.push({ next: new Map(), fail: 0, out: [] }) - 1;
        this.nodes[s]!.next.set(ch, n);
      }
      s = n;
    }
    this.nodes[s]!.out.push({ len: word.length, entityId });
  }

  private build() {
    const queue: number[] = [];
    for (const n of this.nodes[0]!.next.values()) queue.push(n);
    while (queue.length) {
      const s = queue.shift()!;
      for (const [ch, t] of this.nodes[s]!.next) {
        let f = this.nodes[s]!.fail;
        while (f !== 0 && !this.nodes[f]!.next.has(ch)) f = this.nodes[f]!.fail;
        const ft = this.nodes[f]!.next.get(ch);
        this.nodes[t]!.fail = ft !== undefined && ft !== t ? ft : 0;
        this.nodes[t]!.out.push(...this.nodes[this.nodes[t]!.fail]!.out);
        queue.push(t);
      }
    }
  }

  /** All whole-word alias hits, longest-first non-overlapping. */
  find(text: string): NameHit[] {
    // Lower-casing can change length for a few code points; map via code-unit-safe per-char fold.
    const hits: NameHit[] = [];
    let s = 0;
    let i = 0;
    // Collapse runs of whitespace to a single space for matching while keeping original offsets.
    const chars: { ch: string; pos: number }[] = [];
    let prevSpace = false;
    for (let p = 0; p < text.length; p++) {
      const c = text[p]!;
      if (/\s/.test(c)) {
        if (!prevSpace) chars.push({ ch: " ", pos: p });
        prevSpace = true;
      } else {
        const l = c.toLowerCase();
        chars.push({ ch: l.length === 1 ? l : c, pos: p });
        prevSpace = false;
      }
    }
    for (i = 0; i < chars.length; i++) {
      const ch = chars[i]!.ch;
      while (s !== 0 && !this.nodes[s]!.next.has(ch)) s = this.nodes[s]!.fail;
      s = this.nodes[s]!.next.get(ch) ?? 0;
      for (const o of this.nodes[s]!.out) {
        const first = chars[i - o.len + 1]!;
        const start = first.pos;
        const end = chars[i]!.pos + 1;
        if (isAlnum(text[start - 1]) || isAlnum(text[end])) continue;
        hits.push({ entityId: o.entityId, start, end });
      }
    }
    const sorted = hits.sort((a, b) => b.end - b.start - (a.end - a.start) || a.start - b.start);
    const kept: NameHit[] = [];
    for (const h of sorted) if (kept.every((k) => h.end <= k.start || h.start >= k.end)) kept.push(h);
    return kept.sort((a, b) => a.start - b.start);
  }
}
