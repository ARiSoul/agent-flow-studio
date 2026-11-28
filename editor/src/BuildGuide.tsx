// "Get started": a short checklist on the canvas of a new flow, read from the flow and its
// validation (never its own state): say what the first step does, give it an output, choose the
// action of an action node, link a step that nothing runs, save, run. Each step opens the right
// field. It hides after the first finished run of the flow, or when the person hides it (kept per
// flow on this machine). It starts on a flow made with New; the Flow menu shows it on any flow.
import { useEffect, useState } from "react";
import { useI18n } from "./i18n";
import type { Doc, Validation } from "./types";

const DEFAULT_PROMPTS = ["Describe the task here. Save your answer as the output `result`.",
  "Describe here what this agent does."];
const hiddenKey = (flow: string) => `afs.guide.${flow}`;

/** The guide shows only on a flow made with New here (or when the Flow menu asks for it). */
export function guideHidden(flow: string): boolean {
  try { return localStorage.getItem(hiddenKey(flow)) !== "show"; } catch { return true; }
}
export function setGuideHidden(flow: string, hidden: boolean) {
  try { if (hidden) localStorage.removeItem(hiddenKey(flow)); else localStorage.setItem(hiddenKey(flow), "show"); } catch { /* no storage */ }
}

type Step = { key: string; done: boolean; go: () => void; names?: string[]; optional?: boolean; label?: string };

export function BuildGuide({ flow, doc, val, dirty, runKey, onField, onSelect, onSave, onRun, onHide, onPassData }: {
  flow: string; doc: Doc; val: Validation | null; dirty: boolean;
  /** Changes when a run of the flow may have ended (the guide checks for a finished run). */
  runKey: unknown;
  /** Selects a node and focuses one of its fields ("prompt", "outputs", "action"). */
  onField: (node: string, field: "prompt" | "outputs" | "action") => void;
  onSelect: (node: string) => void;
  onSave: () => void; onRun: () => void; onHide: () => void;
  /** Gives `agent` an input from `ref` (the output of the step before it). */
  onPassData: (agent: string, ref: string) => void;
}) {
  const { t } = useI18n();
  const [ran, setRan] = useState<boolean | null>(null);
  useEffect(() => {
    let live = true;
    fetch(`/api/flows/${encodeURIComponent(flow)}/runs?limit=1&status=done`).then((r) => (r.ok ? r.json() : { total: 0 }))
      .then((d) => { if (live) setRan((d.total ?? 0) > 0); }).catch(() => { if (live) setRan(false); });
    return () => { live = false; };
  }, [flow, runKey]);
  if (ran !== false) return null;  // still checking, or the flow already ran: no guide
  const s = doc.spec;
  const actionless = Object.entries(s.agents).find(([, a]) => a.action && (!a.action.connector || !a.action.name));
  const unreached = (val?.errors ?? []).find((e) => e.code === "spec.unreachable" && e.nodes.length);
  const problems = (val?.errors ?? []).length;
  const steps: Step[] = [];
  // every model step (not action or subflow nodes), in flow order from the start
  const order = [s.start, ...Object.keys(s.agents).filter((n) => n !== s.start)];
  const plain = order.filter((n) => s.agents[n] && !s.agents[n].action && !s.agents[n].subflow);
  const defaults = [...DEFAULT_PROMPTS, t("default.agentPrompt")];
  const noPrompt = plain.filter((n) => { const a = s.agents[n]; return !a.prompt_file && (!a.prompt?.trim() || defaults.includes(a.prompt.trim())); });
  const noOutput = plain.filter((n) => !Object.keys(s.agents[n].outputs ?? {}).length);
  const many = plain.length > 1;
  if (plain.length) {
    steps.push({ key: many ? "guide.promptEach" : "guide.prompt", done: !noPrompt.length, names: many ? noPrompt : undefined,
      go: () => onField(noPrompt[0] ?? plain[0], "prompt") });
    steps.push({ key: many ? "guide.outputEach" : "guide.output", done: !noOutput.length, names: many ? noOutput : undefined,
      go: () => onField(noOutput[0] ?? plain[0], "outputs") });
  }
  // a step after another that takes nothing from it: offer to pass the first output on
  for (const e of s.edges ?? []) {
    const from = s.agents[e.from], to = s.agents[e.to];
    const out = Object.keys(from?.outputs ?? {})[0];
    if (!from || !to || to.action || to.subflow || !out || Object.keys(to.inputs ?? {}).length) continue;
    steps.push({ key: `guide.passData:${e.to}`, label: t("guide.passData", { agent: e.to, ref: `${e.from}.${out}` }),
      done: false, optional: true, go: () => onPassData(e.to, `${e.from}.${out}`) });
    break;
  }
  if (actionless) steps.push({ key: "guide.action", done: false, go: () => onField(actionless[0], "action") });
  if (unreached) steps.push({ key: "guide.link", done: false, go: () => onSelect(unreached.nodes[0]) });
  steps.push({ key: "guide.save", done: !dirty, go: onSave });
  steps.push({ key: "guide.run", done: false, go: onRun });
  const next = steps.find((x) => !x.done && !x.optional);
  return (
    <aside className="build-guide" aria-label={t("guide.title")}>
      <div className="build-guide-head">
        <b>{t("guide.title")}</b>
        <button className="link small" onClick={onHide}>{t("guide.hide")}</button>
      </div>
      <ol>
        {steps.map((x) => (
          <li key={x.key} className={`${x.done ? "done" : ""}${x === next ? " next" : ""}${x.optional ? " optional" : ""}`}>
            <button className="build-guide-step" onClick={x.go}
              aria-label={`${x.label ?? t(x.key as "guide.prompt")}${x.names?.length ? ` (${x.names.join(", ")})` : ""}${x.done ? ` — ${t("guide.done")}` : ""}`}>
              <span className="build-guide-mark" aria-hidden="true">{x.done ? "✓" : "○"}</span>
              <span>{x.label ?? t(x.key as "guide.prompt")}
                {x.names && x.names.length > 0 && <span className="build-guide-names"> ({x.names.join(", ")})</span>}</span>
              {x.key === "guide.run" && problems > 0 && <span className="tag warn">{t("guide.problems", { n: String(problems) })}</span>}
            </button>
          </li>))}
      </ol>
      <p className="build-guide-foot">{t("guide.foot")}</p>
    </aside>
  );
}
