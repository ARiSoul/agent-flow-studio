// Edits of a Claude Code flow's view (doc.spec + doc.side) that keep the two in step: the agent
// a step uses, its tools as Claude Code names, the `on` of a link out of a human gate, a renamed
// step and a new one. Pure (they change the draft they are given), so they are tested alone.
import type { CCAgentInfo, CCSide, CCStepSide } from "./ccFlow.ts";
import type { AgentRaw, Doc } from "./types";

/** The name of a Claude Code agent file (the server's rule, claude_code/view.py). */
export const AGENT_NAME = /^[a-z0-9][a-z0-9-]{0,63}$/;
/** The Claude Code tools the view keeps as the studio's workspace tools (view.py NATIVE_TO_TOOL). */
export const NATIVE: Record<string, string> = {
  Read: "workspace.read", Glob: "workspace.glob", Grep: "workspace.grep",
  Edit: "workspace.edit", Write: "workspace.write", Bash: "workspace.bash",
};
const BACK: Record<string, string> = Object.fromEntries(Object.entries(NATIVE).map(([k, v]) => [v, k]));
/** A new agent's tools: the studio's read-only default plus Write for its own work files. */
export const DEFAULT_TOOLS = ["Read", "Glob", "Grep", "Write"];
export type On = "approve" | "reply" | null;

const emptySide = (): CCSide => ({ steps: {}, order: [], edges: [], inputs: {}, agents_extra_tools: {}, layout_extra: {}, rules: "ok" });
const emptyStep = (): CCStepSide => ({ reads: [], writes: [], shows: [], note: "" });

/** The side entry of a step (made when it is missing). */
export function ccStep(d: Doc, id: string): CCStepSide {
  d.side ??= emptySide();
  return (d.side.steps[id] ??= emptyStep());
}

/** The agent file a step uses (the step id when the side does not name one, as the server reads it). */
export const ccAgentOf = (doc: Doc, id: string): string => doc.side?.steps[id]?.agent ?? id;

/** The steps of the flow that use the same agent file as `id` (`id` first). */
export function ccSameAgent(doc: Doc, id: string): string[] {
  const name = ccAgentOf(doc, id);
  return [id, ...Object.keys(doc.spec.agents).filter((s) => s !== id && ccAgentOf(doc, s) === name)];
}

/** A step's tools as Claude Code names: its view tools and the ones the view cannot name. */
export function ccToolsOf(doc: Doc, id: string): string[] {
  const a = doc.spec.agents[id];
  const own = (a?.tools ?? []).map((t) => BACK[t] ?? t);
  const extra = doc.side?.agents_extra_tools[ccAgentOf(doc, id)] ?? [];
  return [...new Set([...own, ...extra])];
}

/** Applies a change of the agent file's fields to every step that uses that file (the server
 * refuses one file with two different versions). */
export function ccSetAgent(d: Doc, id: string, fn: (a: AgentRaw) => void): void {
  for (const s of ccSameAgent(d, id)) fn(d.spec.agents[s]);
}

/** Sets a step's tools (Claude Code names): the native ones as view tools, the others in the side. */
export function ccSetTools(d: Doc, id: string, names: string[]): void {
  const native = names.filter((t) => t in NATIVE).map((t) => NATIVE[t]);
  ccSetAgent(d, id, (a) => { a.tools = native; });
  d.side ??= emptySide();
  d.side.agents_extra_tools[ccAgentOf(d, id)] = names.filter((t) => !(t in NATIVE));
}

/** The view fields of an agent file (as the server's to_view gives them). */
function fieldsOf(info: CCAgentInfo): Pick<AgentRaw, "description" | "prompt" | "tools" | "model"> {
  return { description: info.description || info.name, prompt: info.body,
    tools: info.tools.filter((t) => t in NATIVE).map((t) => NATIVE[t]), model: info.model ?? undefined };
}

/** The step uses another agent file: it takes that file's fields (or, when another step of this
 * flow already uses it, that step's, which may hold unsaved edits). */
export function ccUseAgent(d: Doc, id: string, info: CCAgentInfo): void {
  const other = Object.keys(d.spec.agents).find((s) => s !== id && ccAgentOf(d, s) === info.name);
  const a = d.spec.agents[id];
  const from = other ? d.spec.agents[other] : fieldsOf(info);
  a.description = from.description;
  a.prompt = from.prompt;
  a.tools = [...(from.tools ?? [])];
  if (from.model) a.model = from.model; else delete a.model;
  const st = ccStep(d, id);
  st.agent = info.name;
  st.user = info.user;
  st.shadows_user = info.shadows_user;
  st.used_by = [...info.used_by];
  if (!other) d.side!.agents_extra_tools[info.name] = info.tools.filter((t) => !(t in NATIVE));
}

/** The agent names a new agent never takes: the agents, the root's agent file stems, the steps'. */
export function ccTakenNames(doc: Doc, agents: CCAgentInfo[], files: string[] = []): Set<string> {
  return new Set([...agents.map((a) => a.name), ...files, ...Object.keys(doc.spec.agents).map((s) => ccAgentOf(doc, s))]);
}

/** A free agent name from `base` (`base`, `base-2`, …) that no agent file and no step uses. */
export function ccFreeName(base: string, doc: Doc, agents: CCAgentInfo[], files: string[] = []): string {
  const taken = ccTakenNames(doc, agents, files);
  let b = base.toLowerCase().replace(/_/g, "-").replace(/[^a-z0-9-]/g, "").replace(/^-+/, "").slice(0, 56) || "agent";
  if (!AGENT_NAME.test(b)) b = "agent";
  let n = b, i = 2;
  while (taken.has(n)) n = `${b}-${i++}`;
  return n;
}

/** "Make a copy": the step keeps the fields it shows and names a new project agent file, which
 * the next Save writes (the server builds its path in the flow's root). */
export function ccMakeCopy(d: Doc, id: string, name: string): void {
  const st = ccStep(d, id);
  const old = st.agent ?? id;
  st.agent = name;
  st.user = false;
  st.shadows_user = false;
  st.used_by = [];
  d.side!.agents_extra_tools[name] = [...(d.side!.agents_extra_tools[old] ?? [])];
  const a = d.spec.agents[id];
  if (!(a.tools ?? []).length && !d.side!.agents_extra_tools[name].length)
    a.tools = DEFAULT_TOOLS.map((t) => NATIVE[t]);  // a user agent with every tool: the default here
}

/** The side entry of each view link (same ends, the same index first, as view._match_edges). */
export function ccEdgeSides(doc: Doc): (number | null)[] {
  const pools = new Map<string, number[]>();
  (doc.side?.edges ?? []).forEach((e, i) => {
    const k = `${e.from}\u0000${e.to}`;
    pools.set(k, [...(pools.get(k) ?? []), i]);
  });
  return (doc.spec.edges ?? []).map((e, i) => {
    const pool = pools.get(`${e.from}\u0000${e.to}`) ?? [];
    const pick = pool.includes(i) ? i : pool[0];
    if (pick === undefined) return null;
    pool.splice(pool.indexOf(pick), 1);
    return pick;
  });
}

/** The `on` of a view link (none when the side has no entry for it). */
export function ccOnOf(doc: Doc, i: number): On {
  const k = ccEdgeSides(doc)[i];
  return k === null || k === undefined ? null : doc.side!.edges[k].on;
}

/** Sets the `on` of a view link; a label that only showed the old `on` follows the new one. */
export function ccSetOn(d: Doc, i: number, on: On): void {
  const e = d.spec.edges?.[i];
  if (!e) return;
  d.side ??= emptySide();
  const k = ccEdgeSides(d)[i];
  let se = k === null || k === undefined ? null : d.side.edges[k];
  if (!se) {
    se = { from: e.from, to: e.to, on: null, label: "" };
    d.side.edges.push(se);
  }
  if ((e.label ?? "") === (se.label || se.on || "")) e.label = se.label || on || "";
  se.on = on;
}

/** Renames a step in the side (the spec is renamed with model.renameNode). */
export function ccRenameStep(d: Doc, from: string, to: string): void {
  const s = d.side;
  if (!s) return;
  if (from in s.steps) s.steps = Object.fromEntries(Object.entries(s.steps).map(([k, v]) => [k === from ? to : k, v]));
  // an agent step keeps its agent file (without a name in the side, the file was the old id)
  if (to in d.spec.agents) (s.steps[to] ??= emptyStep()).agent ??= from;
  s.order = s.order.map((x) => (x === from ? to : x));
  for (const e of s.edges) {
    if (e.from === from) e.from = to;
    if (e.to === from) e.to = to;
  }
}

/** What a Claude Code agent file holds of a step: a pasted studio agent loses the rest (ports,
 * connectors, autonomy, context, action, subflow…) and a model Claude Code does not know. */
export function ccCleanAgent(a: AgentRaw, models: string[]): AgentRaw {
  const out: AgentRaw = { description: a.description, prompt: a.prompt ?? "", tools: a.tools ?? [] };
  if (a.model && !a.model.includes("/") && models.includes(a.model)) out.model = a.model;
  if (a.max_runs !== undefined) out.max_runs = a.max_runs;
  if (a.join) out.join = a.join;
  return out;
}

/** A step added on the canvas: its side entry (a new agent step names a new agent file with the
 * default tools), and a link out of a human gate goes on approve (no `if` here). `models`: the
 * Claude Code models (a pasted step keeps only one of them); `files`: the root's agent files. */
export function ccNewStep(d: Doc, id: string, agents: CCAgentInfo[], models: string[] = [], files: string[] = []): void {
  if (d.side?.steps[id]) delete d.side.steps[id];  // never the side of a step deleted before
  const st = ccStep(d, id);
  if (!d.side!.order.includes(id)) d.side!.order.push(id);
  if (id in d.spec.agents) {
    d.spec.agents[id] = ccCleanAgent(d.spec.agents[id], models);
    st.agent = ccFreeName(id, d, agents, files);
    st.user = false;
    d.spec.agents[id].tools = DEFAULT_TOOLS.map((t) => NATIVE[t]);
    d.side!.agents_extra_tools[st.agent] = [];
  }
  (d.spec.edges ?? []).forEach((e, i) => {
    if (e.to !== id && e.from !== id) return;
    if (e.if !== undefined) delete e.if;
    if (d.spec.gates?.[e.from]?.kind === "human" && ccOnOf(d, i) === null) {
      e.label = "";
      ccSetOn(d, i, "approve");
    }
  });
}

/** A deleted step: its side entry, its place in the order and the side entries of its links go
 * (a new step or link with the same name would take them back). Call before removeNode. */
export function ccRemoveStep(d: Doc, id: string): void {
  const s = d.side;
  if (!s) return;
  delete s.steps[id];
  s.order = s.order.filter((x) => x !== id);
  s.edges = s.edges.filter((e) => e.from !== id && e.to !== id);
}

/** Deleted links (view indexes): their side entries go too. Call before the spec edges change. */
export function ccDropEdges(d: Doc, drop: Set<number>): void {
  const s = d.side;
  if (!s || !drop.size) return;
  const sides = ccEdgeSides(d);
  const gone = new Set([...drop].map((i) => sides[i]).filter((k): k is number => k !== null && k !== undefined));
  s.edges = s.edges.filter((_, k) => !gone.has(k));
}
