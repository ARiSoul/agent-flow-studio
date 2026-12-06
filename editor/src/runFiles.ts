// The files an output names, how to show them, and the order of a gate's outputs (pure, tested).
import { splitQuestions } from "./questions.ts";

/** A `file` output's value: {name, path, size}. */
export type FileRef = { name: string; path: string; size?: number };
export type FileKind = "image" | "video" | "text" | "other";

const IMAGE = /\.(png|jpe?g|gif|webp|svg)$/i;
const VIDEO = /\.(mp4|m4v|mov|webm)$/i;
const TEXT = /\.(txt|md|json|jsonl|ya?ml|csv|log|js|mjs|ts|tsx|jsx|py|css|html|xml|glsl|vert|frag|toml|ini|sh|ps1)$/i;

export const kindOf = (path: string): FileKind =>
  IMAGE.test(path) ? "image" : VIDEO.test(path) ? "video" : TEXT.test(path) ? "text" : "other";

const one = (v: unknown): FileRef | null => {
  if (!v || typeof v !== "object" || Array.isArray(v)) return null;
  const o = v as { name?: unknown; path?: unknown; size?: unknown };
  if (typeof o.path !== "string" || !o.path) return null;
  const name = typeof o.name === "string" && o.name ? o.name : o.path.split("/").pop()!;
  return { name, path: o.path, size: typeof o.size === "number" ? o.size : undefined };
};

/** The files of an output: one file, a list of files, or none (any other value). */
export function filesOf(v: unknown): FileRef[] {
  if (Array.isArray(v)) {
    const out = v.map(one);
    return out.length && out.every(Boolean) ? (out as FileRef[]) : [];
  }
  const f = one(v);
  return f ? [f] : [];
}

/** Where an output goes in a gate's card: what you act on first, data last (folded). */
export type GatePlace = "questions" | "files" | "text" | "data";

/** `type` is the flow's output type (markdown, text, file, json, choice…). */
export function placeOf(type: string, value: unknown): GatePlace {
  if (filesOf(value).length) return "files";
  if (typeof value === "string" && ["markdown", "text"].includes(type)) {
    return splitQuestions(value).some((p) => p.question) ? "questions" : "text";
  }
  return "data";
}

const RANK: Record<GatePlace, number> = { questions: 0, files: 1, text: 2, data: 3 };

/** A gate's outputs in the order the person acts on them, and the data ones apart. When every
 * output is data, none is put apart (the card would show nothing). Stable inside a place. */
export function orderGate<T extends { place: GatePlace }>(outs: T[]): { main: T[]; other: T[] } {
  const sorted = outs.map((o, i) => [o, i] as const)
    .sort(([a, i], [b, j]) => RANK[a.place] - RANK[b.place] || i - j).map(([o]) => o);
  const main = sorted.filter((o) => o.place !== "data");
  return main.length ? { main, other: sorted.filter((o) => o.place === "data") } : { main: sorted, other: [] };
}

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Splits a text at the names of run files (their full path or their name), so each can become
 * a link. A name counts only as a whole word: "a.svg" is not found in "data.svg". */
export function splitFileNames(text: string, names: string[]): (string | { name: string })[] {
  if (!names.length || !text) return [text];
  const sorted = [...new Set(names)].filter(Boolean).sort((a, b) => b.length - a.length);
  const re = new RegExp(`(?<![\\w./-])(${sorted.map(escape).join("|")})(?![\\w/-]|\\.\\w)`, "g");
  const out: (string | { name: string })[] = [];
  let at = 0;
  for (const m of text.matchAll(re)) {
    if (m.index! > at) out.push(text.slice(at, m.index));
    out.push({ name: m[1] });
    at = m.index! + m[0].length;
  }
  if (at < text.length) out.push(text.slice(at));
  return out;
}

/** The first words of a Markdown text on one line, without its marks (#, *, >, `, links). */
export function plainLine(md: string, n = 140): string {
  const s = md.replace(/^\s*(?:#{1,6}|>|[-*+]|\d+[.)])\s+/gm, "").replace(/\*\*|__|[*_`]/g, "")
    .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/\s+/g, " ").trim();
  return s.length > n ? `${s.slice(0, n)}…` : s;
}
