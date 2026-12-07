// Claude Code flows (a skill with a ```yaml flow block and its agent files) in the editor: the
// API calls (open, check, save over the disk version, its stamp) and the pure parts — what a disk
// change does, the merged flow list, the problems as a validation, the selection after a reload
// and the diff of the owned parts. No React here, so the pure parts are tested alone.
import { call, MUTATE } from "./api.ts";
import type { ServerParam } from "./i18n/server";
import type { Doc, FlowError, FlowRaw, FlowSummary, Selection, Validation } from "./types";

/** What the files say about a step that the spec cannot hold (claude_code/view.py). */
export interface CCStepSide {
  agent?: string;  // the agent file's name (agent steps)
  message?: string;
  reads: string[];
  writes: string[];
  shows: string[];
  note: string;
  max_runs?: number;
  join?: string;
  user?: boolean;  // a user agent (~/.claude/agents): read-only here
  shadows_user?: boolean;
  used_by?: string[];
}
export interface CCInput {
  type: "text" | "number" | "choice" | "bool" | "path";
  optional?: boolean;
  default?: unknown;
  options?: string[];
  description?: string;
  key?: boolean;
}
export interface CCSide {
  steps: Record<string, CCStepSide>;
  order: string[];
  edges: { from: string; to: string; on: "approve" | "reply" | null; label: string }[];
  inputs: Record<string, CCInput>;
  agents_extra_tools: Record<string, string[]>;
  layout_extra: Record<string, unknown>;
  rules: string;
}
/** An agent a step can use: the flow's root's `.claude/agents`, then `~/.claude/agents` (user). */
export interface CCAgentInfo {
  name: string;
  description: string;
  model: string | null;
  tools: string[];  // Claude Code names; [] = every tool
  body: string;
  user: boolean;
  shadows_user: boolean;
  used_by: string[];
  hash?: string;  // the file's content hash when it was read: Save sends it back (agent_base)
}
export interface CCProblem { code: string; msg: string; params?: Record<string, ServerParam>; nodes: string[] }
/** GET /api/cc-flows/{name}. */
export interface CCLoaded {
  spec: FlowRaw;
  side: CCSide;
  problems: CCProblem[];
  stamp: string;
  read_only: boolean;
  root: string;
  skill_path: string;
  agents?: CCAgentInfo[];
  agent_files?: string[];  // the stems of the root's agent files (a new agent never takes one)
}
/** The open Claude Code flow for the editor's parts (EditorCtx.cc; null for studio flows). */
export interface CCState { side: CCSide; stamp: string; readOnly: boolean; name: string; agents: CCAgentInfo[]; files: string[] }
/** A save: the new stamp, the disk version when it changed, read-only, or a problem (422). */
export type CCSaved = { stamp: string; agent_base?: Record<string, string>; agents?: CCAgentInfo[]; agent_files?: string[] } | { conflict: CCLoaded } | { readOnly: true }
  | { problem: { msg: string; code?: string; params?: Record<string, ServerParam> } };

const path = (name: string) => `/api/cc-flows/${encodeURIComponent(name)}`;

/** The Claude Code flows of the workspace; none when the server does not know them yet. */
export const listCC = () => call<FlowSummary[]>("/api/cc-flows").then((r) => r.data).catch(() => [] as FlowSummary[]);
export const loadCC = (name: string) => call<CCLoaded>(path(name)).then((r) => r.data);
export const stampCC = (name: string) => call<{ stamp: string }>(`${path(name)}/stamp`).then((r) => r.data.stamp);
export const validateCC = (name: string, doc: Doc) =>
  call<{ problems: CCProblem[]; detail?: unknown }>(`${path(name)}/validate`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ spec: doc.spec, side: doc.side ?? {} }),
  }).then((r) => {
    if (r.status === 422) throw new Error(JSON.stringify(r.data.detail ?? "invalid"));
    return ccValidation(r.data.problems);
  });
/** Writes the owned parts when the disk is still at `base`; `force` saves over a change (the
 * person confirmed; the server also needs the browser's same-origin request). */
export async function saveCC(name: string, doc: Doc, base: string, force = false,
  agentBase: Record<string, string> = {}): Promise<CCSaved> {
  const r = await call<{ stamp?: string; agent_base?: Record<string, string>; agents?: CCAgentInfo[]; agent_files?: string[]; detail?: unknown; disk?: CCLoaded }>(path(name), {
    method: "PUT", headers: MUTATE,
    body: JSON.stringify({ spec: doc.spec, side: doc.side ?? {}, base, force, agent_base: agentBase }),
  }, [409]);
  const d = r.data.detail;
  if (r.status === 409 && d === "changed" && r.data.disk) return { conflict: r.data.disk };
  if (r.status === 409 && d === "read_only") return { readOnly: true };
  if (r.status === 409 || r.status === 422) {
    if (d && typeof d === "object" && "msg" in d) return { problem: d as { msg: string } };
    return { problem: { msg: typeof d === "string" ? d : JSON.stringify(d ?? "invalid") } };
  }
  return { stamp: r.data.stamp ?? base, agent_base: r.data.agent_base, agents: r.data.agents, agent_files: r.data.agent_files };
}

/** The agent hashes after a save: the save's reply names only the agent files it wrote (the
 * editor holds their fields); every other agent keeps the hash of the fields the editor read, so
 * a later switch to one that Claude Code changed is a conflict, never a silent overwrite. */
export function ccMergeBase(before: Record<string, string>, wrote: Record<string, string> = {}): Record<string, string> {
  return { ...before, ...wrote };
}

/** The agents after a save: the ones it wrote take their fields as written (a step switched away
 * and back to one gets the saved edit, never the fields read at open); a new one is added. */
export function ccMergeAgents(before: CCAgentInfo[], wrote: CCAgentInfo[] = []): CCAgentInfo[] {
  const byName = new Map(wrote.map((a) => [a.name, a]));
  const out = before.map((a) => byName.get(a.name) ?? a);
  for (const a of wrote) if (!before.some((b) => b.name === a.name)) out.push(a);
  return out;
}

/** The command that runs the flow in Claude Code (`/<flow> key=value …`) and the root it runs in. */
export const ccRunCommand = (name: string, inputs: Record<string, unknown> = {}) =>
  call<{ command: string; cwd: string }>(`${path(name)}/run-command?inputs=${encodeURIComponent(JSON.stringify(inputs))}`)
    .then((r) => { if (r.status === 422) throw new Error(JSON.stringify((r.data as { detail?: unknown }).detail)); return r.data; });
/** Opens a terminal in the flow's root with `claude` and the command (the person asked for it). */
export const ccTerminal = (name: string, inputs: Record<string, unknown> = {}) =>
  call<{ ok: boolean; command: string }>(`${path(name)}/terminal`, { method: "POST", headers: MUTATE, body: JSON.stringify({ inputs }) })
    .then((r) => { if (r.status === 422) throw new Error(JSON.stringify((r.data as { detail?: unknown }).detail)); return r.data; });
/** Writes the current conducting rules into the skill (a new or old section). */
export const ccPutRules = (name: string) =>
  call<{ stamp: string }>(`${path(name)}/rules`, { method: "POST", headers: MUTATE }).then((r) => r.data.stamp);

/** A new disk stamp: nothing to do, reload it (no edits here), or ask the person (edits here). */
export function ccDirtyConflict(localDirty: boolean, base: string, disk: string): "none" | "reload" | "ask" {
  if (base === disk) return "none";
  return localDirty ? "ask" : "reload";
}

/** What a poll does with a disk stamp: as ccDirtyConflict, but a stamp the person was already
 * asked about (and closed the window on) is not asked again while the edits are still here. */
export function ccPollDecision(localDirty: boolean, base: string, disk: string, asked: string): "none" | "reload" | "ask" {
  const what = ccDirtyConflict(localDirty, base, disk);
  return what === "ask" && disk === asked ? "none" : what;
}

/** A poll's result still applies: the flow it read is the open one, and no save started since
 * the tick began (else it could show a version older than the save). */
export function ccPollFresh(tick: { name: string; saves: number },
  now: { name: string | null; current: string | null; saves: number; saving: boolean }): boolean {
  return now.name === tick.name && now.current === tick.name && now.saves === tick.saves && !now.saving;
}

/** One flow list for the picker: studio flows, then Claude Code flows; a name already listed is
 * marked (the server reports the clash as a problem; only the first one opens). */
export function mergeFlows(studio: FlowSummary[], cc: FlowSummary[]): FlowSummary[] {
  const seen = new Set<string>();
  const out: FlowSummary[] = [];
  for (const f of [...studio.map((x) => ({ ...x, kind: x.kind ?? "studio" as const })),
    ...cc.map((x) => ({ ...x, kind: "claude-code" as const }))]) {
    out.push(seen.has(f.name) ? { ...f, clash: true } : f);
    seen.add(f.name);
  }
  return out;
}

/** The server's problems in the shape of a studio validation (all of them are errors). */
export function ccValidation(problems: CCProblem[]): Validation {
  return { ok: problems.length === 0, errors: problems.map((p): FlowError => ({ loc: "", ...p })) };
}

/** The selection after a reload from the disk: kept while what it points at is still there. */
export function ccKeepSelection(sel: Selection, spec: FlowRaw): Selection {
  if (!sel) return null;
  if (sel.kind === "node") return sel.id in spec.agents || sel.id in (spec.gates ?? {}) ? sel : null;
  if (sel.kind === "edge") return sel.index < (spec.edges ?? []).length ? sel : null;
  return spec.agents[sel.agent]?.inputs?.[sel.input]?.from ? sel : null;
}

const list = (v?: string[]) => (v ?? []).join(", ");

/** The owned parts as texts to compare: "flow" (title, description, inputs, steps, links) and one
 * per step (its agent file's fields, its block fields, its prompt). Positions are not a part. */
export function ccParts(doc: Doc): Record<string, string> {
  const s = doc.spec, side = doc.side;
  const ids = Object.keys(s.agents).concat(Object.keys(s.gates ?? {}));
  const order = [...(side?.order ?? []).filter((i) => ids.includes(i)), ...ids.filter((i) => !side?.order.includes(i))];
  const edges = (s.edges ?? []).map((e, i) => {
    const se = side?.edges[i];
    const on = se && se.from === e.from && se.to === e.to ? se.on : null;
    return `link: ${e.from} → ${e.to}${on ? ` on ${on}` : ""}${e.when ? ` when ${e.when}` : ""}${e.label ? ` (${e.label})` : ""}`;
  });
  const out: Record<string, string> = {
    flow: [`title: ${s.title}`, `description: ${s.description ?? ""}`,
      ...Object.entries(side?.inputs ?? {}).map(([k, v]) => `input ${k}: ${JSON.stringify(v)}`),
      `steps: ${order.join(", ")}`, ...edges].join("\n"),
  };
  for (const id of order) {
    const st: Partial<CCStepSide> = side?.steps[id] ?? {};
    const common = [`reads: ${list(st.reads)}`, `writes: ${list(st.writes)}`, `shows: ${list(st.shows)}`,
      `note: ${st.note ?? ""}`];
    const a = s.agents[id];
    if (a) {
      out[id] = [`agent: ${st.agent ?? id}`, `description: ${a.description ?? ""}`, `model: ${a.model ?? ""}`,
        `tools: ${list(a.tools)}`, `max_runs: ${a.max_runs ?? 3}`, `join: ${a.join ?? "all"}`,
        `message: ${st.message ?? ""}`, ...common, "prompt:", a.prompt ?? ""].join("\n");
    } else {
      const g = s.gates![id];
      out[id] = [`gate: ${g.kind}`, `message: ${g.kind === "stop" ? g.message ?? "" : st.message ?? ""}`, ...common].join("\n");
    }
  }
  // line endings are not a change (an agent file written on Windows has CRLF)
  for (const k of Object.keys(out)) out[k] = out[k].replace(/\r\n/g, "\n");
  return out;
}

/** The parts that differ between two versions: mine first, then the parts only the other has. */
export function ccChangedParts(mine: Doc, other: Doc): string[] {
  const a = ccParts(mine), b = ccParts(other);
  const keys = [...Object.keys(a), ...Object.keys(b).filter((k) => !(k in a))];
  return keys.filter((k) => a[k] !== b[k]);
}

/** A unified diff of two texts (removed = a, added = b) that diffLines() reads; "" when equal. */
export function unifiedDiff(a: string, b: string, context = 3): string {
  if (a === b) return "";
  const x = a.split("\n"), y = b.split("\n");
  const n = x.length, m = y.length;
  type Op = { k: " " | "-" | "+"; t: string; o: number; n: number };
  const ops: Op[] = [];
  let i = 0, j = 0;
  if (n * m > 4_000_000) {  // too long to compare line by line: all of one, then all of the other
    for (const t of x) ops.push({ k: "-", t, o: i++, n: j });
    for (const t of y) ops.push({ k: "+", t, o: i, n: j++ });
  } else {
    const w = m + 1, lcs = new Uint32Array((n + 1) * w);  // lcs[i][j]: common lines of x[i..] and y[j..]
    for (let p = n - 1; p >= 0; p--)
      for (let q = m - 1; q >= 0; q--)
        lcs[p * w + q] = x[p] === y[q] ? lcs[(p + 1) * w + q + 1] + 1 : Math.max(lcs[(p + 1) * w + q], lcs[p * w + q + 1]);
    while (i < n || j < m) {
      if (i < n && j < m && x[i] === y[j]) ops.push({ k: " ", t: x[i], o: i++, n: j++ });
      else if (j >= m || (i < n && lcs[(i + 1) * w + j] >= lcs[i * w + j + 1])) ops.push({ k: "-", t: x[i], o: i++, n: j });
      else ops.push({ k: "+", t: y[j], o: i, n: j++ });
    }
  }
  // hunks: the changed lines with `context` same lines around them; close ones join
  const out: string[] = [];
  let k = 0;
  while (k < ops.length) {
    while (k < ops.length && ops[k].k === " ") k++;
    if (k >= ops.length) break;
    const start = Math.max(0, k - context);
    let end = k;
    for (;;) {
      while (end < ops.length && ops[end].k !== " ") end++;
      let next = end;
      while (next < ops.length && ops[next].k === " ") next++;
      if (next < ops.length && next - end <= 2 * context) { end = next; continue; }
      end = Math.min(ops.length, end + context);
      break;
    }
    const h = ops.slice(start, end);
    const olen = h.filter((o) => o.k !== "+").length, nlen = h.filter((o) => o.k !== "-").length;
    out.push(`@@ -${h[0].o + 1},${olen} +${h[0].n + 1},${nlen} @@`, ...h.map((o) => o.k + o.t));
    k = end;
  }
  return out.join("\n");
}
