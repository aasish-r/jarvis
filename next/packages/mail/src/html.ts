// A small, safe HTML reader. It never builds a DOM, never runs anything and never touches innerHTML or
// DOMParser: the page enforces Trusted Types, and this must run in Node too. It reads tags as plain strings.

export interface Tag {
  name: string;
  attrs: Record<string, string>;
}
type Token = { t: "open"; tag: Tag; self: boolean } | { t: "close"; name: string } | { t: "text"; text: string };

const VOID = new Set([
  "area",
  "base",
  "br",
  "col",
  "embed",
  "hr",
  "img",
  "input",
  "link",
  "meta",
  "source",
  "track",
  "wbr",
]);
/** Their content is never text a person reads. JSON-LD is pulled out of `script` separately. */
const RAW = new Set(["script", "style", "title", "textarea", "noscript", "template", "xmp"]);
const SKIP = new Set(["head", "script", "style", "title", "noscript", "template", "svg", "xmp", "object"]);
const BLOCK = new Set([
  "address",
  "article",
  "aside",
  "blockquote",
  "body",
  "caption",
  "center",
  "dd",
  "div",
  "dl",
  "dt",
  "fieldset",
  "figcaption",
  "figure",
  "footer",
  "form",
  "h1",
  "h2",
  "h3",
  "h4",
  "h5",
  "h6",
  "header",
  "hr",
  "html",
  "li",
  "main",
  "nav",
  "ol",
  "p",
  "pre",
  "section",
  "table",
  "tbody",
  "tfoot",
  "thead",
  "tr",
  "ul",
]);

const NAMED: Record<string, string> = {
  nbsp: " ",
  amp: "&",
  lt: "<",
  gt: ">",
  quot: '"',
  apos: "'",
  rsquo: "’",
  lsquo: "‘",
  rdquo: "”",
  ldquo: "“",
  ndash: "–",
  mdash: "—",
  hellip: "…",
  copy: "©",
  reg: "®",
  trade: "™",
  bull: "•",
  middot: "·",
  times: "×",
  rarr: "→",
  larr: "←",
  harr: "↔",
  raquo: "»",
  laquo: "«",
  ensp: " ",
  emsp: " ",
  thinsp: " ",
  zwnj: "",
  zwj: "",
  shy: "",
  deg: "°",
  rupee: "₹",
};

export function decodeEntities(s: string): string {
  return s.replace(/&(#\d{1,7}|#x[0-9a-f]{1,6}|[a-z][a-z0-9]{1,8});?/gi, (m, body: string) => {
    if (body[0] === "#") {
      const code = body[1] === "x" || body[1] === "X" ? Number.parseInt(body.slice(2), 16) : Number(body.slice(1));
      return code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : "";
    }
    const v = NAMED[body.toLowerCase()];
    return v ?? m;
  });
}

function parseAttrs(src: string): Record<string, string> {
  const out: Record<string, string> = {};
  const re = /([^\s"'>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?/g;
  for (const m of src.matchAll(re)) {
    const name = (m[1] ?? "").toLowerCase();
    if (!name || name in out) continue;
    out[name] = decodeEntities(m[2] ?? m[3] ?? m[4] ?? "");
  }
  return out;
}

/** Where a tag that starts at `i` ends, honouring quoted attribute values. */
function tagEnd(s: string, i: number): number {
  let q = "";
  for (let j = i + 1; j < s.length; j++) {
    const c = s[j];
    if (q) {
      if (c === q) q = "";
    } else if (c === '"' || c === "'") {
      // Only a quote right after `=` opens a value; a stray quote elsewhere is ignored.
      if (/=\s*$/.test(s.slice(Math.max(i, j - 4), j))) q = c;
    } else if (c === ">") return j;
  }
  return -1;
}

export function tokens(html: string): Token[] {
  const out: Token[] = [];
  const s = html;
  let lower: string | undefined;
  let i = 0;
  let text = "";
  const flush = () => {
    if (text) out.push({ t: "text", text });
    text = "";
  };
  while (i < s.length) {
    const lt = s.indexOf("<", i);
    if (lt < 0) {
      text += s.slice(i);
      break;
    }
    text += s.slice(i, lt);
    i = lt;
    if (s.startsWith("<!--", i)) {
      const e = s.indexOf("-->", i + 4);
      i = e < 0 ? s.length : e + 3;
      continue;
    }
    if (s[i + 1] === "!" || s[i + 1] === "?") {
      const e = s.indexOf(">", i);
      i = e < 0 ? s.length : e + 1;
      continue;
    }
    const m = /^<(\/?)([a-zA-Z][a-zA-Z0-9:-]*)/.exec(s.slice(i, i + 64));
    if (!m) {
      text += "<";
      i++;
      continue;
    }
    const end = tagEnd(s, i);
    if (end < 0) {
      text += s.slice(i);
      break;
    }
    flush();
    const name = (m[2] ?? "").toLowerCase();
    if (m[1]) {
      out.push({ t: "close", name });
      i = end + 1;
      continue;
    }
    const inner = s.slice(i + m[0].length, end);
    const self = /\/\s*$/.test(inner);
    out.push({ t: "open", tag: { name, attrs: parseAttrs(inner.replace(/\/\s*$/, "")) }, self });
    i = end + 1;
    if (RAW.has(name) && !self) {
      lower ??= s.toLowerCase();
      const close = lower.indexOf(`</${name}`, i);
      const stop = close < 0 ? s.length : close;
      // Raw content stays undecoded: JSON-LD inside a script is plain JSON.
      out.push({ t: "text", text: s.slice(i, stop) });
      i = stop;
    }
  }
  flush();
  return out;
}

/** Hidden on purpose: preheaders and tracking text often say things the visible mail does not. */
export function hidden(tag: Tag): boolean {
  if ("hidden" in tag.attrs) return true;
  const style = (tag.attrs.style ?? "").toLowerCase().replace(/\s+/g, "");
  if (/display:none|visibility:hidden|mso-hide:all/.test(style)) return true;
  return /max-height:0(?![.\d])/.test(style) && /overflow:hidden/.test(style);
}

type Open = { name: string; hidden: boolean; skip: boolean };

/** Close tags the way a browser would when a new cell, row or item starts without closing the last one. */
function implied(stack: Open[], name: string): number {
  const closes: Record<string, string[]> = {
    td: ["td", "th"],
    th: ["td", "th"],
    tr: ["td", "th", "tr"],
    li: ["li"],
    p: ["p"],
    option: ["option"],
  };
  const list = closes[name];
  if (!list) return 0;
  let n = 0;
  for (let k = stack.length - 1; k >= 0; k--) {
    const top = stack[k]?.name ?? "";
    if (list.includes(top)) n = stack.length - k;
    else if (top === "table" || top === "tbody" || top === "thead" || top === "ul" || top === "ol") break;
    else if (name !== "tr") break;
  }
  return n;
}

/** How far down the stack a close tag may look. Mail with thousands of unclosed tags stays linear. */
const REACH = 64;

/**
 * Walk the tokens with an element stack. `visit` sees each token with whether it sits inside something hidden
 * or inside content that is never shown (head, script, style).
 */
export function walk(html: string, visit: (tok: Token, hiddenNow: boolean, skipNow: boolean) => void): void {
  const stack: Open[] = [];
  let hiddenDepth = 0;
  let skipDepth = 0;
  const pop = () => {
    const o = stack.pop();
    if (!o) return;
    if (o.hidden) hiddenDepth--;
    if (o.skip) skipDepth--;
    visit({ t: "close", name: o.name }, hiddenDepth > 0 || o.hidden, skipDepth > 0 || o.skip);
  };
  for (const tok of tokens(html)) {
    if (tok.t === "open") {
      const drop = implied(stack, tok.tag.name);
      for (let k = 0; k < drop; k++) pop();
      visit(tok, hiddenDepth > 0, skipDepth > 0);
      if (!tok.self && !VOID.has(tok.tag.name)) {
        const o = { name: tok.tag.name, hidden: hidden(tok.tag), skip: SKIP.has(tok.tag.name) };
        stack.push(o);
        if (o.hidden) hiddenDepth++;
        if (o.skip) skipDepth++;
      }
    } else if (tok.t === "close") {
      let k = stack.length - 1;
      const floor = Math.max(0, stack.length - REACH);
      while (k >= floor && stack[k]?.name !== tok.name) k--;
      if (k < floor) continue;
      while (stack.length > k) pop();
    } else visit(tok, hiddenDepth > 0, skipDepth > 0);
  }
}

/** The text a person sees, one block per line, table cells joined by " | ". */
export function htmlToText(html: string): string {
  const out: string[] = [];
  walk(html, (tok, h, skip) => {
    if (tok.t === "open") {
      const n = tok.tag.name;
      if (n === "br" || BLOCK.has(n)) out.push("\n");
      else if (n === "td" || n === "th") out.push(" | ");
      else if (n === "img" && !h && !skip && tok.tag.attrs.alt && /₹|rs\.?|inr/i.test(tok.tag.attrs.alt)) {
        // A rupee sign drawn as an image still says "rupees".
        out.push(" ₹ ");
      }
    } else if (tok.t === "close") {
      if (BLOCK.has(tok.name)) out.push("\n");
      else if (tok.name === "td" || tok.name === "th") out.push(" | ");
    } else if (!h && !skip) {
      out.push(decodeEntities(tok.text).replace(/[\s\u00a0]+/g, " "));
    }
  });
  return tidy(out.join(""));
}

const cells = (line: string) => line.split("|").map((c) => c.trim());

/** Clean the lines, then turn a row of labels over a row of values into "label: value" lines. */
export function tidy(text: string): string {
  const lines = text
    .split("\n")
    .map((l) =>
      l
        .replace(/[ \t]+/g, " ")
        .replace(/(\s*\|\s*)+/g, " | ")
        .replace(/^\s*\|\s*|\s*\|\s*$/g, "")
        .trim(),
    )
    .filter((l) => l !== "" && l !== "|");
  const out: string[] = [];
  for (let k = 0; k < lines.length; k++) {
    const head = lines[k] ?? "";
    const next = lines[k + 1] ?? "";
    const a = cells(head);
    const b = cells(next);
    // A header row over a value row. Two cells are usually "label | value" instead, so they need more proof.
    const header =
      a.length >= 2 &&
      a.length === b.length &&
      !/\d/.test(head) &&
      !a.some((c) => c.endsWith(":")) &&
      (a.length >= 3 ? b.filter((c) => /\d/.test(c)).length * 2 >= b.length : b.every((c) => /\d/.test(c)));
    if (header) {
      // Every value row under the header: one row is one "label: value" a line; several rows (two cards, two
      // passengers) keep each row on its own line, so no figure is paired with another row's label.
      const rows = [b];
      for (let j = k + 2; j < lines.length; j++) {
        const r = cells(lines[j] ?? "");
        if (r.length !== a.length || !r.some((c) => /\d/.test(c))) break;
        rows.push(r);
      }
      if (rows.length === 1)
        a.forEach((label, j) => {
          out.push(`${label}: ${b[j] ?? ""}`);
        });
      else for (const r of rows) out.push(a.map((label, j) => `${label}: ${r[j] ?? ""}`).join("; "));
      k += rows.length;
    } else out.push(head);
  }
  return out.join("\n");
}

/** Every JSON-LD block in the page, parsed. Broken blocks are skipped. */
export function jsonLd(html: string): unknown[] {
  const found: unknown[] = [];
  let inLd = false;
  for (const tok of tokens(html)) {
    if (tok.t === "open" && tok.tag.name === "script") {
      inLd = /ld\+json/i.test(tok.tag.attrs.type ?? "");
    } else if (tok.t === "close" && tok.name === "script") inLd = false;
    else if (tok.t === "text" && inLd) {
      const raw = tok.text.trim();
      for (const attempt of [raw, decodeEntities(raw)]) {
        try {
          found.push(JSON.parse(attempt));
          break;
        } catch {
          // try the decoded form, then give up on this block
        }
      }
    }
  }
  return found;
}

type Thing = Record<string, unknown>;
const typeName = (itemtype: string | undefined) =>
  (itemtype ?? "")
    .trim()
    .split(/\s+/)[0]
    ?.replace(/^https?:\/\/schema\.org\//i, "") ?? "";

function put(scope: Thing, props: string[], value: unknown): void {
  for (const p of props) {
    const had = scope[p];
    scope[p] = had === undefined ? value : Array.isArray(had) ? [...had, value] : [had, value];
  }
}

/** Schema.org microdata as plain objects shaped like JSON-LD (`@type` plus properties). Linear in the page. */
export function microdata(html: string): Thing[] {
  if (!/itemscope/i.test(html)) return [];
  const top: Thing[] = [];
  type Frame = { name: string; scope?: Thing; props?: string[]; target?: Thing; text?: string[] };
  const frames: Frame[] = [];
  // Kept beside the frames so neither the nearest scope nor the text collectors need a walk of the stack.
  const scopes: Thing[] = [];
  const collecting: Frame[] = [];
  const pop = (): void => {
    const f = frames.pop();
    if (!f) return;
    if (f.scope) scopes.pop();
    if (f.text) {
      collecting.pop();
      if (f.props && f.target) put(f.target, f.props, f.text.join("").replace(/\s+/g, " ").trim());
    }
  };
  for (const tok of tokens(html)) {
    if (tok.t === "open") {
      const { name, attrs } = tok.tag;
      const props = attrs.itemprop ? attrs.itemprop.split(/\s+/).filter(Boolean) : undefined;
      const parent = scopes.at(-1);
      const leaf = tok.self || VOID.has(name);
      if ("itemscope" in attrs) {
        const thing: Thing = { "@type": typeName(attrs.itemtype) };
        if (props && parent) put(parent, props, thing);
        else top.push(thing);
        if (!leaf) {
          frames.push({ name, scope: thing });
          scopes.push(thing);
        }
        continue;
      }
      if (props && parent) {
        const direct =
          attrs.content ??
          (name === "a" || name === "link" || name === "area" ? attrs.href : undefined) ??
          (name === "img" ? attrs.src : undefined) ??
          (name === "time" ? attrs.datetime : undefined);
        if (direct !== undefined || leaf) put(parent, props, direct ?? "");
        else {
          const f: Frame = { name, props, target: parent, text: [] };
          frames.push(f);
          collecting.push(f);
          continue;
        }
      }
      if (!leaf) frames.push({ name });
    } else if (tok.t === "close") {
      // Only a close that matches something near the top closes it; a stray one is ignored.
      let k = frames.length - 1;
      const floor = Math.max(0, frames.length - 64);
      while (k >= floor && frames[k]?.name !== tok.name) k--;
      if (k < floor) continue;
      while (frames.length > k) pop();
    } else if (collecting.length) {
      // A property's text is short; only the innermost few collect it, and each stops at a few hundred chars.
      const t = decodeEntities(tok.text);
      for (let k = Math.max(0, collecting.length - 8); k < collecting.length; k++) {
        const f = collecting[k] as Frame;
        if (f.text && f.text.length < 50) f.text.push(t.slice(0, 300));
      }
    }
  }
  while (frames.length) pop();
  return top;
}
