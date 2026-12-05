// Where a model comes from: agent → flow → workspace → studio → AFS_MODEL ("env") → the Claude
// Code default ("cli"). The server resolves the levels above the flow (catalog.default_model /
// default_from); these helpers add the flow and the agent, so every level can say which model it
// uses and which parent gives it.

import type { MessageKey } from "./i18n/en.ts";

type T = (key: MessageKey, vars?: Record<string, string | number>) => string;

export type ModelFrom = "agent" | "flow" | "workspace" | "studio" | "env" | "cli";
/** The model a node or level runs with and where it comes from. From "cli", `name` is the model
 * Claude Code runs a session with no model on (null: not known yet). */
export type ModelOf = { name: string | null; from: ModelFrom };

/** What this machine's Claude Code says of its models (`/api/catalog` → cli_models). */
export type CliModels = { default?: string | null; resolve?: Record<string, string>; names?: Record<string, string> };

const MODELS_ALIASES = new Set(["fable", "opus", "sonnet", "haiku"]);

type Cat = { default_model?: string | null; default_from?: string | null; cli_models?: CliModels | null } | null | undefined;

const own = (m?: string | null) => (m && m !== "inherit" ? m : null);

/** What a flow with no model of its own runs on (the workspace's, the studio's…). */
export function aboveFlow(cat: Cat): ModelOf {
  const from = cat?.default_from;
  return cat?.default_model && (from === "workspace" || from === "studio" || from === "env")
    ? { name: cat.default_model, from } : { name: cat?.cli_models?.default ?? null, from: "cli" };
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
export function aboveWorkspace(studio: string | null | undefined, env: string | null | undefined,
  cli?: CliModels | null): ModelOf {
  return studio ? { name: studio, from: "studio" } : env ? { name: env, from: "env" }
    : { name: cli?.default ?? null, from: "cli" };
}

/** A model name with the exact model it runs on: an alias says it ("sonnet → claude-sonnet-5-5");
 * a full id, a provider's model or an unknown name stays as it is. */
export function modelText(name: string, cli?: CliModels | null): string {
  const real = name.includes("/") ? undefined : cli?.resolve?.[name];
  return real && real !== name ? `${name} → ${real}` : name;
}

/** In words at a level (`here`): its own "opus → claude-opus-5-5", an inherited one with its
 * source ("… (from the workspace)"), or Claude Code's ("claude-opus-5-5 (from Claude Code)"). */
export function modelWords(m: ModelOf, t: T, here: ModelFrom, cli?: CliModels | null): string {
  if (m.from === "cli" && !m.name) return t("model.cliDefault");  // not known yet
  const text = modelText(m.name ?? "", cli);
  if (m.from === here) return text;
  return t("model.inherited", { model: text, from: t(`model.from.${m.from}` as MessageKey) });
}

/** Short, for a section's header: "claude-opus-5-5 · Claude Code", or the level's own model. */
export function modelBrief(m: ModelOf, t: T, here: ModelFrom, cli?: CliModels | null): string {
  if (m.from === "cli" && !m.name) return t("model.cliDefault");
  const text = modelText(m.name ?? "", cli);
  return m.from === here ? text : `${text} · ${t(`node.modelFromShort.${m.from}` as MessageKey)}`;
}

/** The models a model field suggests, each with what it runs on: an alias its exact model, another
 * id Claude Code's name for it, a `provider/model` its provider. "inherit" only where it means
 * something (an agent: the flow's model, said by `inheritLabel`); above, an empty field inherits. */
export function modelOptions(models: string[], providers: { name: string; title?: string | null; kind?: string }[] = [],
  inherit = false, cli?: CliModels | null, inheritLabel?: string): { value: string; label?: string }[] {
  let group = "";
  return models.filter((m) => inherit || m !== "inherit").map((m) => {
    const pv = m.includes("/") ? providers.find((x) => x.name === m.split("/", 1)[0]) : undefined;
    const real = cli?.resolve?.[m];
    const kind = m === "inherit" ? "inherit" : pv ? `pv:${pv.name}` : real && real !== m ? "alias" : MODELS_ALIASES.has(m) ? "alias" : "fixed";
    const sep = group !== "" && kind !== group && kind !== "inherit" && group !== "inherit";  // a line between groups
    group = kind;
    if (kind === "inherit") return { value: m, label: inheritLabel };  // what the field inherits
    if (pv) return { value: m, label: [pv.title ?? pv.name, pv.kind].filter(Boolean).join(" · "), sep };
    // an alias follows the newest: its exact model; a fixed id: Claude Code's name for it
    if (real && real !== m) return { value: m, label: `→ ${real}`, sep };
    return { value: m, label: cli?.names?.[m], sep };
  });
}
