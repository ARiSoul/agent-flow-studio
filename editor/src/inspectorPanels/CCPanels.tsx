/** The Inspector of a Claude Code flow: what its files hold, and nothing of the studio's own
 * engine (connectors, MCPs, autonomy, context, retry, schedules, typed IO, providers). An agent
 * step edits its agent file (description, prompt, tools by Claude Code name, model) and its step
 * in the block; a gate its kind, message, note and what it shows; a link its `on` (out of a
 * human gate), label and `when`; the flow its title, inputs, conducting rules and the command
 * that runs it in Claude Code. */
import { useState } from "react";
import { ccAgentOf, ccOnOf, ccRenameStep, ccSetAgent, ccSetOn, ccSetTools, ccStep, ccToolsOf, type On } from "../ccEdit";
import { ccPutRules, type CCInput, type CCState } from "../ccFlow";
import { CCRunBody } from "../CCRun";
import { CommitInput, Field, ListInput, NumberInput } from "../fields";
import { useI18n } from "../i18n";
import { nodeNames, renameNode, SLUG } from "../model";
import { SearchScope } from "../Section";
import type { Catalog, Doc, GateRaw } from "../types";
import { CCStepSec } from "./CCStepSec";
import { Sec, type Props, type Update } from "./shared";

type CCProps = { doc: Doc; update: Update; cc: CCState };

/** The step's name (its id in the block): renames the step in the view and in the side. */
function StepName({ id, doc, update, select }: CCProps & { id: string; select: Props["select"] }) {
  const { t } = useI18n();
  return <Field label={t("insp.name")} hint={t("insp.nameHint")}>
    <CommitInput value={id} pattern={SLUG} onCommit={(v) => {
      if (nodeNames(doc.spec).includes(v)) return t("insp.nameTaken");
      update((d) => { renameNode(d.spec, id, v); ccRenameStep(d, id, v); });
      select({ kind: "node", id: v });
      return null;
    }} />
  </Field>;
}

/** The Claude Code tools (and any other the file lists, such as an MCP tool) as checkboxes. */
function CCTools({ id, doc, update, catalog, disabled }: CCProps & { id: string; catalog: Catalog; disabled: boolean }) {
  const { t } = useI18n();
  const chosen = ccToolsOf(doc, id);
  const all = [...(catalog.cc_tools ?? ["Read", "Glob", "Grep", "Edit", "Write", "Bash", "WebFetch", "WebSearch"])];
  const others = chosen.filter((x) => !all.includes(x));
  const toggle = (name: string, on: boolean) => update((d) => ccSetTools(d, id,
    on ? [...chosen, name] : chosen.filter((x) => x !== name)));
  return <div className="tools" role="group" aria-label={t("insp.tools")}>
    {chosen.length === 0 && <span className="muted small">{t("cc.allTools")}</span>}
    {[...all, ...others].map((n) => (
      <label key={n} className="check">
        <input type="checkbox" checked={chosen.includes(n)} disabled={disabled || (chosen.length === 1 && chosen.includes(n))}
          onChange={(e) => toggle(n, e.target.checked)} />
        <span>{n}</span>
        {(n === "Edit" || n === "Write" || n === "Bash") && <span className="muted small">{t("insp.write")}</span>}
      </label>))}
  </div>;
}

/** The model of the agent file: the CLI's aliases and fixed ids (no providers here). */
function CCModel({ value, catalog, disabled, onChange }: { value: string; catalog: Catalog; disabled: boolean; onChange: (v: string) => void }) {
  const { t } = useI18n();
  const models = catalog.models.filter((m) => !m.includes("/"));
  return <select value={value} disabled={disabled} aria-label={t("insp.model")} onChange={(e) => onChange(e.target.value)}>
    <option value="">{t("cc.modelNone")}</option>
    {value && !models.includes(value) && <option value={value}>{value}</option>}
    {models.map((m) => <option key={m} value={m}>{m}</option>)}
  </select>;
}

export function CCAgentPanel({ id, doc, update, select, catalog, cc }: CCProps & { id: string; select: Props["select"]; catalog: Catalog }) {
  const { t, tn } = useI18n();
  const a = doc.spec.agents[id];
  const user = !!doc.side?.steps[id]?.user;
  const file = ccAgentOf(doc, id);
  const setA = (fn: (x: typeof a) => void) => update((d) => ccSetAgent(d, id, fn));
  return (
    <SearchScope scope="cc-agent" head={<StepName id={id} doc={doc} update={update} cc={cc} select={select} />}>
      <CCStepSec id={id} doc={doc} update={update} cc={cc} />
      <Sec id="cc.agentFile" title={t("cc.secAgent")} meta={file} defaultOpen>
        {user && <p className="muted small">{t("cc.userFieldsOff")}</p>}
        <Field label={t("insp.description")} hint={t("cc.descriptionHint")}>
          <textarea rows={2} value={a.description} disabled={user} onChange={(e) => { const v = e.target.value; setA((x) => { x.description = v; }); }} />
        </Field>
        <Field label={t("insp.prompt")} hint={t("cc.promptHint")}>
          <textarea className="mono" rows={12} spellCheck={false} value={a.prompt ?? ""} disabled={user}
            onChange={(e) => { const v = e.target.value; setA((x) => { x.prompt = v; }); }} />
        </Field>
      </Sec>
      <Sec id="cc.tools" title={t("insp.tools")} meta={tn("insp.sumTools", ccToolsOf(doc, id).length)}>
        <CCTools id={id} doc={doc} update={update} cc={cc} catalog={catalog} disabled={user} />
        <p className="muted small">{t("cc.toolsHint")}</p>
      </Sec>
      <Sec id="cc.model" title={t("insp.model")} meta={a.model || t("cc.modelNone")}>
        <Field label={t("insp.model")} hint={t("cc.modelHint")}>
          <CCModel value={a.model ?? ""} catalog={catalog} disabled={user}
            onChange={(v) => setA((x) => { if (v) x.model = v; else delete x.model; })} />
        </Field>
      </Sec>
      <Sec id="cc.loop" title={t("cc.secLoop")} meta={t("insp.maxRunsMeta", { n: a.max_runs ?? 3 })} defaultOpen>
        <div className="grid2">
          <Field label={t("io.maxRuns")} hint={t("cc.maxRunsHint")}>
            <NumberInput value={a.max_runs ?? 3} min={1} max={20} step={1}
              onChange={(v) => update((d) => { const x = d.spec.agents[id]; if (v === null) delete x.max_runs; else x.max_runs = v; })} />
          </Field>
          <Field label={t("io.join")} hint={t("io.joinHint")}>
            <select value={a.join ?? "all"} onChange={(e) => { const v = e.target.value as "all" | "any"; update((d) => { d.spec.agents[id].join = v; }); }}>
              <option value="all">{t("io.joinAll")}</option>
              <option value="any">{t("io.joinAny")}</option>
            </select>
          </Field>
        </div>
      </Sec>
    </SearchScope>
  );
}

const firstLine = (s: string) => s.split("\n").map((x) => x.trim()).find(Boolean)?.slice(0, 80) ?? "";

export function CCGatePanel({ id, doc, update, select, cc }: CCProps & { id: string; select: Props["select"] }) {
  const { t } = useI18n();
  const g = doc.spec.gates![id];
  const st = doc.side?.steps[id];
  const set = (fn: (s: NonNullable<typeof st>) => void) => update((d) => fn(ccStep(d, id)));
  return (
    <SearchScope scope="cc-gate" head={<StepName id={id} doc={doc} update={update} cc={cc} select={select} />}>
      <Sec id="cc.gate" title={t("insp.secGate")} meta={t(`node.${g.kind}`)} defaultOpen>
        <Field label={t("insp.gateKind")} hint={t("cc.gateKindHint")}>
          <select value={g.kind} onChange={(e) => { const v = e.target.value as GateRaw["kind"]; update((d) => { d.spec.gates![id].kind = v; }); }}>
            <option value="human">{t("node.human")}</option>
            <option value="stop">{t("node.stop")}</option>
          </select>
        </Field>
        {g.kind === "stop"
          ? <Field label={t("insp.stopMessage")} hint={t("cc.stopMessageHint")}>
              <textarea rows={3} value={g.message ?? ""} onChange={(e) => {
                const v = e.target.value; update((d) => { const x = d.spec.gates![id]; if (v) x.message = v; else delete x.message; });
              }} />
            </Field>
          : <>
            <Field label={t("cc.gateMessage")} hint={t("cc.gateMessageHint")}>
              <textarea rows={2} value={st?.message ?? ""} onChange={(e) => { const v = e.target.value; set((s) => { s.message = v; }); }} />
            </Field>
            <Field label={t("cc.shows")} hint={t("cc.showsHint")}>
              <ListInput value={st?.shows} placeholder="plan.md, critic.md" onCommit={(v) => set((s) => { s.shows = v; })} />
            </Field>
          </>}
        <Field label={t("cc.note")} hint={t("cc.gateNoteHint")}>
          <textarea rows={2} value={st?.note ?? ""} onChange={(e) => {
            const v = e.target.value;
            update((d) => { ccStep(d, id).note = v; d.spec.gates![id].label = firstLine(v) || id; });
          }} />
        </Field>
      </Sec>
    </SearchScope>
  );
}

export function CCEdgePanel({ index, doc, update }: { index: number; doc: Doc; update: Update }) {
  const { t } = useI18n();
  const e = doc.spec.edges![index];
  if (!e) return null;
  const human = doc.spec.gates?.[e.from]?.kind === "human";
  const on = ccOnOf(doc, index);
  return (
    <>
      <p className="edge-title"><code>{e.from}</code> → <code>{e.to}</code></p>
      {(human || on) && <Field label={t("cc.on")} hint={t(human ? "cc.onHint" : "cc.onNotHuman")}>
        <select value={on ?? ""} aria-label={t("cc.on")} onChange={(ev) => { const v = (ev.target.value || null) as On; update((d) => ccSetOn(d, index, v)); }}>
          <option value="">{t("cc.onNone")}</option>
          <option value="approve">{t("cc.onApprove")}</option>
          <option value="reply">{t("cc.onReply")}</option>
        </select>
      </Field>}
      <Field label={t("insp.edgeLabel")} hint={t("cc.labelHint")}>
        <input value={e.label ?? ""} maxLength={40}
          onChange={(ev) => { const v = ev.target.value; update((d) => { d.spec.edges![index].label = v; }); }} />
      </Field>
      <Field label={t("insp.condition")} hint={t("cc.whenHint")}>
        <textarea rows={3} value={e.when ?? ""} onChange={(ev) => { const v = ev.target.value; update((d) => { d.spec.edges![index].when = v; }); }} />
      </Field>
    </>
  );
}

const INPUT_TYPES: CCInput["type"][] = ["text", "number", "choice", "bool", "path"];

/** The block's inputs (`side.inputs`): type, optional, default, options, description, key. */
function CCInputs({ doc, update }: { doc: Doc; update: Update }) {
  const { t } = useI18n();
  const inputs = doc.side?.inputs ?? {};
  const setIn = (k: string, fn: (x: CCInput) => void) => update((d) => { if (d.side?.inputs[k]) fn(d.side.inputs[k]); });
  const rename = (k: string, v: string) => update((d) => {
    if (!d.side) return;
    d.side.inputs = Object.fromEntries(Object.entries(d.side.inputs).map(([n, x]) => [n === k ? v : n, x]));
  });
  const add = () => update((d) => {
    if (!d.side) return;
    let n = "input", i = 2;
    while (n in d.side.inputs) n = `input_${i++}`;
    d.side.inputs[n] = { type: "text" };
  });
  return <div className="cc-inputs">
    {Object.keys(inputs).length === 0 && <p className="muted small">{t("cc.noInputs")}</p>}
    {Object.entries(inputs).map(([k, x]) => (
      <fieldset key={k} className="cc-input">
        <legend className="mono">{k}</legend>
        <div className="grid2">
          <Field label={t("insp.name")}>
            <CommitInput value={k} pattern={/^[A-Za-z_][A-Za-z0-9_]*$/} onCommit={(v) => {
              if (v in inputs) return t("insp.nameTaken");
              rename(k, v);
              return null;
            }} />
          </Field>
          <Field label={t("cc.inputType")}>
            <select value={x.type} onChange={(e) => { const v = e.target.value as CCInput["type"]; setIn(k, (y) => { y.type = v; if (v !== "choice") delete y.options; }); }}>
              {INPUT_TYPES.map((ty) => <option key={ty} value={ty}>{t(`cc.type.${ty}`)}</option>)}
            </select>
          </Field>
        </div>
        {x.type === "choice" && <Field label={t("cc.options")}>
          <ListInput value={x.options} onCommit={(v) => setIn(k, (y) => { y.options = v; })} />
        </Field>}
        <Field label={t("cc.default")}>
          {x.type === "bool"
            ? <select value={x.default === undefined || x.default === null ? "" : String(x.default)}
                onChange={(e) => { const v = e.target.value; setIn(k, (y) => { if (v === "") delete y.default; else y.default = v === "true"; }); }}>
                <option value="">—</option><option value="true">true</option><option value="false">false</option>
              </select>
            : <input key={String(x.default ?? "")} defaultValue={x.default === undefined || x.default === null ? "" : String(x.default)}
                onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
                onBlur={(e) => {  // committed on leave: "9." is not a number while it is typed
                  const v = e.target.value;
                  setIn(k, (y) => {
                    if (v === "") delete y.default;
                    else y.default = y.type === "number" && v.trim() !== "" && !Number.isNaN(Number(v)) ? Number(v) : v;
                  });
                }} />}
        </Field>
        <Field label={t("insp.description")}>
          <input value={x.description ?? ""} onChange={(e) => { const v = e.target.value; setIn(k, (y) => { if (v) y.description = v; else delete y.description; }); }} />
        </Field>
        <div className="row">
          <label className="check inline"><input type="checkbox" checked={!!x.optional}
            onChange={(e) => { const v = e.target.checked; setIn(k, (y) => { if (v) y.optional = true; else delete y.optional; }); }} />{t("app.optional")}</label>
          <label className="check inline" title={t("cc.keyHint")}><input type="checkbox" checked={!!x.key}
            onChange={(e) => { const v = e.target.checked; update((d) => {
              for (const [n, y] of Object.entries(d.side?.inputs ?? {})) { if (n === k && v) y.key = true; else delete y.key; }
            }); }} />{t("cc.key")}</label>
          <span className="grow" />
          <button className="small" onClick={() => update((d) => { if (d.side) delete d.side.inputs[k]; })}>{t("insp.remove")}</button>
        </div>
      </fieldset>))}
    <button className="small" onClick={add}>{t("cc.addInput")}</button>
  </div>;
}

/** The conducting rules section of the SKILL.md: current, old or missing; written on request. */
function CCRules({ cc, dirty, reload }: { cc: CCState; dirty: boolean; reload?: () => void }) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const state = cc.side.rules;
  return <div className="field">
    <p className={state === "ok" ? "small" : "warn-text small"} role="status">{t(`cc.rules.${state === "ok" || state === "old" ? state : "missing"}`)}</p>
    {state !== "ok" && <>
      <button className="small" disabled={busy || dirty || cc.readOnly} title={dirty ? t("cc.rulesSaveFirst") : undefined}
        onClick={async () => {
          setBusy(true); setErr(null);
          try { await ccPutRules(cc.name); reload?.(); } catch (e) { setErr(String((e as Error).message ?? e)); } finally { setBusy(false); }
        }}>{t(state === "old" ? "cc.rulesUpdate" : "cc.rulesAdd")}</button>
      {dirty && <span className="field-hint">{t("cc.rulesSaveFirst")}</span>}
    </>}
    {err && <p className="field-err">{err}</p>}
  </div>;
}

export function CCFlowPanel({ doc, update, cc, dirty, reload }: CCProps & { dirty: boolean; reload?: () => void }) {
  const { t, tn } = useI18n();
  const nIn = Object.keys(doc.side?.inputs ?? {}).length;
  return (
    <SearchScope scope="cc-flow">
      <Sec id="cc.flow" title={t("cc.secFlow")} meta={t("cc.tag")} defaultOpen>
        <Field label={t("cc.title")}>
          <input value={doc.spec.title} onChange={(e) => { const v = e.target.value; update((d) => { d.spec.title = v; }); }} />
        </Field>
        <Field label={t("insp.description")} hint={t("cc.flowDescriptionHint")}>
          <textarea rows={2} value={doc.spec.description ?? ""} onChange={(e) => { const v = e.target.value; update((d) => { d.spec.description = v; }); }} />
        </Field>
      </Sec>
      <Sec id="cc.run" title={t("cc.runTitle")} defaultOpen>
        <CCRunBody key={JSON.stringify(doc.side?.inputs ?? {})} name={cc.name} inputs={doc.side?.inputs ?? {}} />
        {dirty && <p className="warn-text small">{t("cc.runUnsaved")}</p>}
      </Sec>
      <Sec id="cc.inputs" title={t("io.inputs")} meta={tn("insp.nInputs", nIn)}>
        <CCInputs doc={doc} update={update} />
      </Sec>
      <Sec id="cc.rules" title={t("cc.secRules")} meta={t(`cc.rulesShort.${cc.side.rules === "ok" || cc.side.rules === "old" ? cc.side.rules : "missing"}`)}>
        <CCRules cc={cc} dirty={dirty} reload={reload} />
      </Sec>
    </SearchScope>
  );
}
