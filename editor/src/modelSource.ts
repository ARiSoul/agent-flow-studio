// Where a model comes from: agent → flow → workspace → studio → AFS_MODEL ("env") → the Claude
// Code default ("cli"). The server resolves the levels above the flow (catalog.default_model /
// default_from); these helpers add the flow and the agent, so every level can say which model it
// uses and which parent gives it.

import type { MessageKey } from "./i18n/en.ts";

type T = (key: MessageKey, vars?: Record<string, string | number>) => string;

export type ModelFrom = "agent" | "flow" | "workspace" | "studio" | "env" | "cli";
/** The model a node or level runs with (null: the Claude Code default) and where it comes from. */
export type ModelOf = { name: string | null; from: ModelFrom };

type Cat = { default_model?: string | null; default_from?: string | null } | null | undefined;

const own = (m?: string | null) => (m && m !== "inherit" ? m : null);

/** What a flow with no model of its own runs on (the workspace's, the studio's…). */
export function aboveFlow(cat: Cat): ModelOf {
  const from = cat?.default_from;
  return cat?.default_model && (from === "workspace" || from === "studio" || from === "env")
    ? { name: cat.default_model, from } : { name: null, from: "cli" };
}

/** The flow's model: its own, else the one above it. */
export function flowModel(flowModel: string | null | undefined, cat: Cat): ModelOf {
  const m = own(flowModel);
  return m ? { name: m, from: "flow" } : aboveFlow(cat);
}

/** An agent's model: its own, else the flow's (which may come from above). */
export function agentModel(agent: string | null | undefined, flow: string | null | undefined, cat: Cat): ModelOf {
  const m = own(agent);
  return m ? { name: m, from: "agent" } : flowModel(flow, cat);
}

/** What a workspace with no model of its own runs on: the studio's, AFS_MODEL or Claude Code's. */
export function aboveWorkspace(studio: string | null | undefined, env: string | null | undefined): ModelOf {
  return studio ? { name: studio, from: "studio" } : env ? { name: env, from: "env" } : { name: null, from: "cli" };
}

/** In words at a level (`here`): its own "opus", an inherited "opus (the workspace's)", or the
 * Claude Code default. */
export function modelWords(m: ModelOf, t: T, here: ModelFrom): string {
  if (m.from === "cli") return t("model.cliDefault");
  if (m.from === here) return m.name ?? "";
  return t("model.inherited", { model: m.name ?? "", from: t(`model.from.${m.from}` as MessageKey) });
}

/** The models a model field suggests: `provider/model` ones say their provider. "inherit" only
 * where it means something (an agent: the flow's model); above, an empty field inherits. */
export function modelOptions(models: string[], providers: { name: string; title?: string | null; kind?: string }[] = [],
  inherit = false): { value: string; label?: string }[] {
  return models.filter((m) => inherit || m !== "inherit").map((m) => {
    const pv = m.includes("/") ? providers.find((x) => x.name === m.split("/", 1)[0]) : undefined;
    return { value: m, label: pv ? [pv.title ?? pv.name, pv.kind].filter(Boolean).join(" · ") : undefined };
  });
}
