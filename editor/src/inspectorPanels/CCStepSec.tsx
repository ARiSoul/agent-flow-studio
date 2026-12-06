/** The block part of a Claude Code step (a `Sec`): the agent file it uses (the root's agents and
 * the user's, tagged), who else uses that file, and the step's own `reads` / `writes` / `note`.
 * A user agent (~/.claude/agents) is read-only here: "Make a copy" names a new project agent,
 * written by the next Save. */
import { AGENT_NAME, ccAgentOf, ccFreeName, ccMakeCopy, ccStep, ccUseAgent } from "../ccEdit";
import type { CCState } from "../ccFlow";
import { useDialog } from "../Dialog";
import { Field, ListInput } from "../fields";
import { useI18n } from "../i18n";
import type { Doc } from "../types";
import { Sec, type Update } from "./shared";

export function CCStepSec({ id, doc, update, cc }: { id: string; doc: Doc; update: Update; cc: CCState }) {
  const { t, tn } = useI18n();
  const dialog = useDialog();
  const st = doc.side?.steps[id];
  const name = ccAgentOf(doc, id);
  const known = cc.agents.find((a) => a.name === name);
  const user = !!st?.user;
  const used = (st?.used_by ?? []).filter((f) => f !== cc.name);
  const set = (fn: (s: NonNullable<typeof st>) => void) => update((d) => fn(ccStep(d, id)));
  const copy = async () => {
    const taken = new Set([...cc.agents.map((a) => a.name), ...Object.keys(doc.spec.agents).map((s) => ccAgentOf(doc, s))]);
    const r = await dialog.form({ title: t("cc.copyTitle", { name }), ok: t("cc.copyOk"), message: t("cc.copyMessage"),
      fields: [{ key: "name", label: t("cc.agentName"), value: ccFreeName(`${name}-copy`, doc, cc.agents), hint: t("cc.agentNameHint"),
        validate: (v) => !AGENT_NAME.test(v.trim()) ? t("cc.agentNameHint") : taken.has(v.trim()) ? t("cc.agentNameTaken") : null }] });
    if (r) update((d) => ccMakeCopy(d, id, r.name.trim()));
  };
  return (
    <Sec id="cc.step" title={t("cc.secStep")} meta={name} defaultOpen>
      <Field label={t("cc.agent")} hint={t("cc.agentHint")}>
        <select value={name} aria-label={t("cc.agent")} onChange={(e) => {
          const info = cc.agents.find((a) => a.name === e.target.value);
          if (info) update((d) => ccUseAgent(d, id, info));
        }}>
          {!known && <option value={name}>{name} · {t("cc.agentNew")}</option>}
          {cc.agents.map((a) => <option key={a.name} value={a.name}>{a.name}{a.user ? ` · ${t("cc.userTag")}` : ""}</option>)}
        </select>
      </Field>
      {user && <p className="cc-user-line small" role="note">{t("cc.userReadOnly")}{" "}
        <button className="small" onClick={copy}>{t("cc.makeCopy")}</button></p>}
      {st?.shadows_user && <p className="muted small">{t("cc.shadows")}</p>}
      {used.length > 0 && <p className="warn-text small" title={used.join(", ")}>
        {tn("cc.usedBy", used.length)}: {used.join(", ")}</p>}
      <Field label={t("cc.reads")} hint={t("cc.filesHint")}>
        <ListInput value={st?.reads} placeholder="inputs.md, plan.md" onCommit={(v) => set((s) => { s.reads = v; })} />
      </Field>
      <Field label={t("cc.writes")} hint={t("cc.filesHint")}>
        <ListInput value={st?.writes} placeholder="report.md" onCommit={(v) => set((s) => { s.writes = v; })} />
      </Field>
      <Field label={t("cc.note")} hint={t("cc.noteHint")}>
        <textarea rows={2} value={st?.note ?? ""} onChange={(e) => { const v = e.target.value; set((s) => { s.note = v; }); }} />
      </Field>
    </Sec>
  );
}
