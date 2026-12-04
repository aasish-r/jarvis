import { Fragment, type ReactNode } from "react";

// Safe markdown subset for Assistant replies: bold, italic, inline code,
// bullet/numbered lists, paragraphs, line breaks; a heading is a bold line.
// Everything is emitted as React text nodes, so HTML in the input stays text.

const INLINE = /`([^`\n]+)`|\*\*([^*\n]+?)\*\*|\*([^*\s][^*\n]*?)\*/g;

function renderInline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let key = 0;
  for (const m of text.matchAll(INLINE)) {
    const at = m.index ?? 0;
    if (at > last) out.push(text.slice(last, at));
    if (m[1] !== undefined) {
      out.push(
        <code key={key++} className="rounded-sm bg-bg-chip px-1">
          {m[1]}
        </code>,
      );
    } else if (m[2] !== undefined) {
      out.push(<strong key={key++}>{renderInline(m[2])}</strong>);
    } else {
      out.push(<em key={key++}>{renderInline(m[3])}</em>);
    }
    last = at + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

type Block =
  | { kind: "p"; lines: string[] }
  | { kind: "ul" | "ol"; items: string[] }
  | { kind: "h"; text: string };

const BULLET = /^\s*[-*+]\s+(.*)$/;
const NUMBER = /^\s*\d+[.)]\s+(.*)$/;
const HEADING = /^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$/;

function parseBlocks(source: string): Block[] {
  const blocks: Block[] = [];
  let current = null as Block | null;
  for (const line of source.replace(/\r\n?/g, "\n").split("\n")) {
    if (line.trim() === "") {
      current = null;
      continue;
    }
    const heading = HEADING.exec(line);
    if (heading) {
      blocks.push({ kind: "h", text: heading[1] });
      current = null;
      continue;
    }
    const bullet = BULLET.exec(line);
    const number = bullet ? null : NUMBER.exec(line);
    const item = bullet ?? number;
    if (item) {
      const kind = bullet ? "ul" : "ol";
      if (current?.kind === kind) current.items.push(item[1]);
      else {
        current = { kind, items: [item[1]] };
        blocks.push(current);
      }
      continue;
    }
    if (current?.kind === "p") current.lines.push(line);
    else {
      current = { kind: "p", lines: [line] };
      blocks.push(current);
    }
  }
  return blocks;
}

export function Markdown({ children }: { children: string }) {
  return (
    <div className="space-y-2">
      {parseBlocks(children).map((block, i) => {
        if (block.kind === "h") {
          return (
            <p key={i} className="font-semibold">
              {renderInline(block.text)}
            </p>
          );
        }
        if (block.kind === "p") {
          return (
            <p key={i} className="whitespace-pre-wrap">
              {block.lines.map((line, j) => (
                <Fragment key={j}>
                  {j > 0 && "\n"}
                  {renderInline(line)}
                </Fragment>
              ))}
            </p>
          );
        }
        const List = block.kind;
        return (
          <List
            key={i}
            className={`ml-5 ${block.kind === "ul" ? "list-disc" : "list-decimal"}`}
          >
            {block.items.map((item, j) => (
              <li key={j}>{renderInline(item)}</li>
            ))}
          </List>
        );
      })}
    </div>
  );
}
