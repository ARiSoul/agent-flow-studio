// Small Markdown renderer for the assistant's replies: builds React elements (never raw HTML), so
// text from the model cannot inject markup. Covers what the assistant writes: headings, paragraphs,
// bold/italic, inline code, fenced code, lists (nested by indent), quotes, rules, tables, links.
import { createContext, useContext, type ReactNode } from "react";

import { parse, type Block } from "./markdownParse";
import { splitFileNames } from "./runFiles.ts";

/** Run files that names in the text open (a gate's or a run's outputs): their names and paths. */
export type FileLinks = { names: string[]; open: (name: string) => void; title: (name: string) => string };
export const FileLinksCtx = createContext<FileLinks | null>(null);

/** Plain text, with the names of run files as links when there are some. */
function plainText(text: string, key: string, fl: FileLinks | null): ReactNode[] {
  if (!fl) return [text];
  return splitFileNames(text, fl.names).map((p, j) => typeof p === "string" ? p
    : <button key={`${key}-f${j}`} type="button" className="link md-file" title={fl.title(p.name)}
      onClick={() => fl.open(p.name)}>{p.name}</button>);
}

const INLINE = /(`[^`\n]+`)|(\*\*[^*\n]+?\*\*|__[^_\n]+?__)|(\*[^*\s][^*\n]*?\*|(?<![A-Za-z0-9])_[^_\s][^_\n]*?_(?![A-Za-z0-9]))|(\[[^\]\n]+\]\([^)\s]+\))/;

function inline(text: string, key: string, fl: FileLinks | null): ReactNode[] {
  const out: ReactNode[] = [];
  let rest = text, n = 0;
  while (rest) {
    const m = INLINE.exec(rest);
    if (!m) { out.push(...plainText(rest, `${key}-t${n}`, fl)); break; }
    if (m.index) out.push(...plainText(rest.slice(0, m.index), `${key}-t${n}`, fl));
    const s = m[0], k = `${key}-${n++}`;
    if (m[1]) {
      const code = s.slice(1, -1);
      const name = fl && splitFileNames(code, fl.names);
      out.push(fl && name && name.length === 1 && typeof name[0] !== "string"
        ? <button key={k} type="button" className="link md-file" title={fl.title(code)} onClick={() => fl.open(code)}><code>{code}</code></button>
        : <code key={k}>{code}</code>);
    }
    else if (m[2]) out.push(<strong key={k}>{inline(s.slice(2, -2), k, fl)}</strong>);
    else if (m[3]) out.push(<em key={k}>{inline(s.slice(1, -1), k, fl)}</em>);
    else {
      const [, label, url] = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(s)!;
      out.push(/^https?:\/\//i.test(url)
        ? <a key={k} href={url} target="_blank" rel="noopener noreferrer">{inline(label, k, fl)}</a>
        : <span key={k}>{inline(label, k, fl)}</span>);
    }
    rest = rest.slice(m.index + s.length);
  }
  return out;
}

const lines = (ls: string[], key: string, fl: FileLinks | null) =>
  ls.flatMap((l, j) => (j ? [<br key={`${key}-br${j}`} />, ...inline(l, `${key}-${j}`, fl)] : inline(l, `${key}-${j}`, fl)));

function render(blocks: Block[], key: string, fl: FileLinks | null): ReactNode[] {
  return blocks.map((b, i) => {
    const k = `${key}${i}`;
    switch (b.t) {
      case "p": return <p key={k}>{lines(b.lines, k, fl)}</p>;
      case "h": {
        const H = (`h${Math.min(b.level + 2, 6)}`) as "h3" | "h4" | "h5" | "h6";  // smaller than the page's
        return <H key={k} className="md-h">{inline(b.text, k, fl)}</H>;
      }
      case "code": return <pre key={k} className="mono">{b.text}</pre>;
      case "quote": return <blockquote key={k}>{render(parse(b.lines), k, fl)}</blockquote>;
      case "hr": return <hr key={k} />;
      case "table": return (
        <div key={k} className="md-table"><table>
          <thead><tr>{b.head.map((c, j) => <th key={j}>{inline(c, `${k}h${j}`, fl)}</th>)}</tr></thead>
          <tbody>{b.rows.map((r, ri) => <tr key={ri}>{r.map((c, j) => <td key={j}>{inline(c, `${k}r${ri}${j}`, fl)}</td>)}</tr>)}</tbody>
        </table></div>);
      case "list": {
        const L = b.ordered ? "ol" : "ul";
        return <L key={k} start={b.ordered && b.start !== 1 ? b.start : undefined}>
          {b.items.map((it, j) => <li key={j}>{lines(it.text, `${k}l${j}`, fl)}{render(it.children, `${k}l${j}c`, fl)}</li>)}
        </L>;
      }
    }
  });
}

export function Markdown({ text }: { text: string }) {
  const fl = useContext(FileLinksCtx);
  return <div className="md">{render(parse(text.replace(/\r\n/g, "\n").split("\n")), "b", fl)}</div>;
}
