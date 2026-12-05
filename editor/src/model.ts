// Pure operations on the flow (each one receives a copy and changes it).
import dagre from "@dagrejs/dagre";
import type { AgentInputRaw, AgentRaw, Arrange, Doc, FlowRaw, GateRaw, IOKind, IOTypeRaw } from "./types";

export const SLUG = /^[a-z][a-z0-9_]{0,39}$/;
export const NODE_W = 280;
export const NODE_H = 96;
const MODEL_H = 18;  // the model badge under an agent's name (card style)
export const PORT_H = 18;  // height of one port row (keep in sync with .port in styles.css)
export const LEGACY_INPUT = "input";  // the one implicit input of flows without `inputs`

export const clone = <T,>(v: T): T => structuredClone(v);

export function nodeNames(spec: FlowRaw): string[] {
  return [...Object.keys(spec.agents), ...Object.keys(spec.gates ?? {})];
}

export function uniqueName(spec: FlowRaw, base: string): string {
  const used = new Set([...nodeNames(spec), ...Object.keys(spec.mcp_servers ?? {})]);
  for (let i = 1; ; i++) if (!used.has(`${base}_${i}`)) return `${base}_${i}`;
}

/** `base`, or `base_2`, `base_3`… when it is already in `used`. */
export function uniqueKey(used: Iterable<string>, base: string): string {
  const s = new Set(used);
  if (!s.has(base)) return base;
  for (let i = 2; ; i++) if (!s.has(`${base}_${i}`)) return `${base}_${i}`;
}

const rekey = <V,>(obj: Record<string, V> | undefined, from: string, to: string) =>
  obj && Object.fromEntries(Object.entries(obj).map(([k, v]) => [k === from ? to : k, v]));

const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const STRINGS = /("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')/;

/** Replaces a reference prefix in an expression (`old.` → `new.`), outside string literals. */
export function renameInExpr(text: string, from: string, to: string): string {
  const re = new RegExp(`(?<![A-Za-z0-9_.])${esc(from)}(?=\\.)`, "g");
  return text.split(STRINGS).map((part, i) => (i % 2 ? part : part.replace(re, to))).join("");
}

/** Agent inputs of the flow, as [agent, input name, input]. */
function allInputs(spec: FlowRaw): [string, string, AgentInputRaw][] {
  return Object.entries(spec.agents).flatMap(([an, a]) =>
    Object.entries(a.inputs ?? {}).map(([n, i]) => [an, n, i] as [string, string, AgentInputRaw]));
}

/** Renames while keeping the key order and updating links, data refs, conditions, start and layout. */
export function renameNode(spec: FlowRaw, from: string, to: string): void {
  if (from in spec.agents) spec.agents = rekey(spec.agents, from, to)!;
  if (spec.gates && from in spec.gates) spec.gates = rekey(spec.gates, from, to);
  if (spec.layout) spec.layout = rekey(spec.layout, from, to);
  if (spec.start === from) spec.start = to;
  for (const e of spec.edges ?? []) {
    if (e.from === from) e.from = to;
    if (e.to === from) e.to = to;
    if (e.if) e.if = renameInExpr(e.if, from, to);
  }
  for (const [, , i] of allInputs(spec))
    if (i.from?.startsWith(`${from}.`)) i.from = `${to}.${i.from.slice(from.length + 1)}`;
}

/** Renames a flow input (root "input") or an agent output (root = agent) and its references. */
export function renameRef(spec: FlowRaw, root: string, from: string, to: string): void {
  if (root === "input") spec.inputs = rekey(spec.inputs, from, to);
  else if (spec.agents[root]) spec.agents[root].outputs = rekey(spec.agents[root].outputs, from, to);
  for (const [, , i] of allInputs(spec)) if (i.from === `${root}.${from}`) i.from = `${root}.${to}`;
  const re = new RegExp(`(?<![A-Za-z0-9_.])${esc(root)}\\.${esc(from)}(?![A-Za-z0-9_])`, "g");
  for (const e of spec.edges ?? [])
    if (e.if) e.if = e.if.split(STRINGS).map((p, k) => (k % 2 ? p : p.replace(re, `${root}.${to}`))).join("");
  if (root === "input" && spec.task) spec.task = spec.task.split(`{${from}}`).join(`{${to}}`);
}

/** Removes a flow input or an agent output; inputs fed by it become free inputs. */
export function removeRef(spec: FlowRaw, root: string, name: string): void {
  if (root === "input") delete spec.inputs?.[name];
  else delete spec.agents[root]?.outputs?.[name];
  for (const [, , i] of allInputs(spec)) if (i.from === `${root}.${name}`) delete i.from;
}

export function removeNode(spec: FlowRaw, id: string): void {
  delete spec.agents[id];
  if (spec.gates) delete spec.gates[id];
  if (spec.layout) delete spec.layout[id];
  spec.edges = (spec.edges ?? []).filter((e) => e.from !== id && e.to !== id);
  for (const [, , i] of allInputs(spec)) if (i.from?.startsWith(`${id}.`)) delete i.from;
}

export function newAgent(description: string, prompt: string): AgentRaw {
  return { description, prompt, tools: [] };
}

export function newGate(kind: GateRaw["kind"], label: string): GateRaw {
  return { kind, label };
}

/** Artifacts written in the flow → agent that writes them. */
export function artifactOwners(spec: FlowRaw): Map<string, string> {
  const m = new Map<string, string>();
  for (const [an, a] of Object.entries(spec.agents))
    for (const w of a.writes ?? []) m.set(w.name, an);
  return m;
}

/** Typed flow inputs; a legacy flow has one text input `input` (also the run id). */
export function flowInputs(spec: FlowRaw): Record<string, IOTypeRaw> {
  if (spec.inputs && Object.keys(spec.inputs).length) return spec.inputs;
  return { [LEGACY_INPUT]: { type: "text", label: spec.input?.label ?? "Input", pattern: spec.input?.pattern } };
}

export const isTyped = (spec: FlowRaw) => Object.keys(spec.inputs ?? {}).length > 0;

/** The value type behind a `from` reference (null when it does not exist). */
export function sourceIO(spec: FlowRaw, ref: string | null | undefined): IOTypeRaw | null {
  if (!ref || !ref.includes(".")) return null;
  ref = ref.replace(/^previous\./, "");  // the same output, in the last finished run
  const [root, name] = [ref.slice(0, ref.indexOf(".")), ref.slice(ref.indexOf(".") + 1)];
  if (root === "input") return flowInputs(spec)[name] ?? null;
  return spec.agents[root]?.outputs?.[name] ?? null;
}

/** Resolved type of an agent input: its own, else its source's, else text. */
export function inputKind(spec: FlowRaw, i: AgentInputRaw): IOKind {
  return i.type || sourceIO(spec, i.from)?.type || "text";
}

/** Nodes with a path to `node` (edges into start are loops and do not count), as in spec.py. */
export function ancestors(spec: FlowRaw, node: string): Set<string> {
  const into = new Map<string, string[]>();
  for (const e of spec.edges ?? []) if (e.to !== spec.start) into.set(e.to, [...(into.get(e.to) ?? []), e.from]);
  const seen = new Set<string>();
  const q = [...(into.get(node) ?? [])];
  while (q.length) {
    const n = q.shift()!;
    if (!seen.has(n)) { seen.add(n); q.push(...(into.get(n) ?? [])); }
  }
  return seen;
}

/** How nodes are drawn (a preference of this browser, not part of the flow). */
export type NodeStyle = "card" | "compact" | "avatar";
export const NODE_STYLES: NodeStyle[] = ["card", "compact", "avatar"];

/** Height of a node on the canvas (it grows with its ports). */
export function nodeHeight(spec: FlowRaw, id: string, style: NodeStyle = "card"): number {
  return nodeSize(spec, id, style).h;
}

/** Width and height of a node in a style (used by the automatic layout). */
export function nodeSize(spec: FlowRaw, id: string, style: NodeStyle = "card"): { w: number; h: number } {
  const S = savedSize(spec, id, style);
  if (S) {  // a size the person set (an agent: tall enough for its ports)
    const a = spec.agents[id];
    const min = a ? agentMinHeight(Math.max(Object.keys(a.inputs ?? {}).length + 1, Object.keys(a.outputs ?? {}).length), style) : 0;
    return { w: S.w, h: Math.max(S.h, min) };
  }
  return autoNodeSize(spec, id, style);
}

/** The size the person gave a node in a style (cards: w/h; compact and avatar: their own). */
export function savedSize(spec: FlowRaw, id: string, style: NodeStyle): { w: number; h: number } | null {
  const L = spec.layout?.[id];
  if (!L) return null;
  if (style === "card") return L.w && L.h ? { w: L.w, h: L.h } : null;
  return L[style] ?? null;
}

/** Sets (or, with null, removes) the size of a node in a style. */
export function setSavedSize(spec: FlowRaw, id: string, style: NodeStyle, size: { w: number; h: number } | null): void {
  spec.layout = spec.layout ?? {};
  const L = (spec.layout[id] = { ...(spec.layout[id] ?? { x: 0, y: 0 }) });
  if (style === "card") {
    if (size) { L.w = size.w; L.h = size.h; } else { delete L.w; delete L.h; }
  } else if (size) L[style] = size;
  else delete L[style];
}

/** The smallest height of a resized agent node: its title and its ports (the description is the
 * part that shrinks). `rows`: port rows. */
export function agentMinHeight(rows: number, style: NodeStyle): number {
  if (style === "avatar") return 90;  // the circle and the name (the ports are on the ring)
  return (style === "compact" ? 46 : 70 + MODEL_H) + rows * PORT_H;
}

/** The size a node takes by itself in a style (its ports included). */
export function autoNodeSize(spec: FlowRaw, id: string, style: NodeStyle = "card"): { w: number; h: number } {
  const a = spec.agents[id];
  if (style === "avatar") return a ? { w: 140, h: 130 } : { w: 120, h: 120 };
  const rows = a ? Math.max(Object.keys(a.inputs ?? {}).length + 1, Object.keys(a.outputs ?? {}).length) : 0;
  if (style === "compact") return a ? { w: 220, h: 46 + rows * PORT_H + 12 } : { w: 220, h: 56 };
  return { w: NODE_W, h: a ? NODE_H + MODEL_H + rows * PORT_H + 24 : NODE_H };  // + the ports block's padding
}

export const ROWS_WIDTH = 1400;  // the width of a row when the visible width is not known
const ROW_GAP = 110;  // between two rows of the "rows" layout

/** Automatic layout, as the flow's `arrange` says: top to bottom (default), left to right, or
 * left to right in rows no wider than `width` (the visible width of the canvas). Only moves the
 * given nodes (all by default). */
export function autoLayout(spec: FlowRaw, only?: Set<string>, style: NodeStyle = "card", width = ROWS_WIDTH): void {
  const how: Arrange = spec.arrange ?? "vertical";
  const g = new dagre.graphlib.Graph();
  g.setGraph(how === "vertical" ? { rankdir: "TB", nodesep: 50, ranksep: 70 } : { rankdir: "LR", nodesep: 40, ranksep: 80 });
  g.setDefaultEdgeLabel(() => ({}));
  const size: Record<string, { w: number; h: number }> = {};
  for (const n of nodeNames(spec)) size[n] = nodeSize(spec, n, style);
  // left to right: every node gets the tallest node's slot and sits at its top, so the steps of a
  // line share their top and the step links (by the head) are straight
  const slot = how === "vertical" ? 0 : Math.max(0, ...Object.values(size).map((z) => z.h));
  for (const n of nodeNames(spec)) g.setNode(n, { width: size[n].w, height: slot || size[n].h });
  for (const e of spec.edges ?? []) if (e.to !== spec.start) g.setEdge(e.from, e.to);
  dagre.layout(g);
  let at: Record<string, { x: number; y: number }> = {};
  for (const n of nodeNames(spec)) {
    const p = g.node(n);
    at[n] = { x: Math.round(p.x - size[n].w / 2), y: Math.round(p.y - (slot || size[n].h) / 2) };
  }
  if (how === "rows") at = inRows(at, size, width);
  spec.layout = spec.layout ?? {};
  for (const n of nodeNames(spec)) if (!only || only.has(n)) spec.layout[n] = at[n];
}

/** Cuts a left-to-right layout into rows no wider than `width`, one under the other, like lines of
 * text. A cut falls only between columns (nodes whose spans overlap stay together), so parallel
 * steps stay side by side; a column wider than `width` gets a row of its own. */
export function inRows(at: Record<string, { x: number; y: number }>, size: Record<string, { w: number; h: number }>,
  width: number): Record<string, { x: number; y: number }> {
  const names = Object.keys(at).sort((a, b) => at[a].x - at[b].x);
  const cols: { l: number; r: number; names: string[] }[] = [];
  for (const n of names) {
    const l = at[n].x, r = at[n].x + size[n].w, last = cols[cols.length - 1];
    if (last && l < last.r) { last.r = Math.max(last.r, r); last.names.push(n); }
    else cols.push({ l, r, names: [n] });
  }
  const rows: { l: number; names: string[] }[] = [];
  for (const c of cols) {
    const row = rows[rows.length - 1];
    if (row && c.r - row.l <= width) row.names.push(...c.names);
    else rows.push({ l: c.l, names: [...c.names] });
  }
  const out: Record<string, { x: number; y: number }> = {};
  let y = 0;
  for (const row of rows) {
    const top = Math.min(...row.names.map((n) => at[n].y));
    const bottom = Math.max(...row.names.map((n) => at[n].y + size[n].h));
    for (const n of row.names) out[n] = { x: at[n].x - row.l, y: at[n].y - top + y };
    y += bottom - top + ROW_GAP;
  }
  return out;
}

/** Ensures a position for every node (the missing ones come from the automatic layout). */
export function ensureLayout(doc: Doc, style: NodeStyle = "card"): Doc {
  const missing = nodeNames(doc.spec).filter((n) => !doc.spec.layout?.[n]);
  if (!missing.length) return doc;
  const d = clone(doc);
  autoLayout(d.spec, Object.keys(d.spec.layout ?? {}).length ? new Set(missing) : undefined, style);
  return d;
}

const empty = (v: unknown) => v === undefined || v === null || v === "" || (Array.isArray(v) && v.length === 0)
  || (Number.isNaN(v as number));

/** Drops the fields of a typed value that are empty or at their default. */
function tidyIO(t: IOTypeRaw): void {
  for (const k of ["label", "description", "default", "min", "max", "pattern", "options", "accept", "contract", "show_if"] as const)
    if (empty(t[k])) delete t[k];
  if (t.required === true) delete t.required;
  if (!t.multiple) delete t.multiple;
  if (!t.draft) delete t.draft;
  if (!t.type) t.type = "text";
}

/** Removes empty fields so the YAML stays clean (the server ignores default values). */
export function tidy(doc: Doc): Doc {
  const d = clone(doc);
  for (const a of Object.values(d.spec.agents)) {
    for (const k of ["tools", "skills", "skills_off", "reads", "writes", "connections", "write_connections"] as const)
      if (Array.isArray(a[k]) && a[k]!.length === 0) delete a[k];
    if (a.model === "" || a.model === null) delete a.model;
    if (!a.autonomy) delete a.autonomy;
    if (!a.icon || !a.icon.trim()) delete a.icon;
    if (a.max_turns === null || Number.isNaN(a.max_turns)) delete a.max_turns;
    for (const i of Object.values(a.inputs ?? {})) {
      if (!i.from) delete i.from;
      if (!i.type) delete i.type;
      if (!i.description) delete i.description;
      if (i.required === true) delete i.required;
    }
    for (const o of Object.values(a.outputs ?? {})) tidyIO(o);
    if (a.inputs && !Object.keys(a.inputs).length) delete a.inputs;
    if (a.outputs && !Object.keys(a.outputs).length) delete a.outputs;
    if (!a.join || a.join === "all") delete a.join;
    if (a.max_runs === 3 || a.max_runs === null || Number.isNaN(a.max_runs)) delete a.max_runs;
  }
  for (const t of Object.values(d.spec.inputs ?? {})) tidyIO(t);
  if (d.spec.inputs && !Object.keys(d.spec.inputs).length) delete d.spec.inputs;
  for (const e of d.spec.edges ?? []) if (!e.if?.trim()) delete e.if;
  if (!d.spec.execution || d.spec.execution === "orchestrator") delete d.spec.execution;
  if (d.spec.max_parallel === 4 || d.spec.max_parallel === null || Number.isNaN(d.spec.max_parallel)) delete d.spec.max_parallel;
  if (d.spec.model === "" || d.spec.model === null) delete d.spec.model;
  if (Array.isArray(d.spec.skills_off) && d.spec.skills_off.length === 0) delete d.spec.skills_off;
  return d;
}

/** Where the run inputs card goes (above and left of the start step), or null with no typed
 * inputs. The canvas draws it there; the first view and click placement count it too. */
export function inputsBox(spec: FlowRaw): { x: number; y: number; w: number; h: number } | null {
  const n = Object.keys(spec.inputs ?? {}).length;
  if (!n) return null;
  const st = spec.layout?.[spec.start] ?? { x: 0, y: 0 };
  const h = 40 + 18 * n;
  return { x: st.x - 250, y: st.y - h - 30, w: 220, h };
}
