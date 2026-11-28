/** Two self-contained parts of the Run panel: "Ask an agent for more" after a run, and the plan of a
 * Resume (what keeps its work, what runs again). */
import type { RefObject } from "react";
import { GrowingTextarea } from "./fields";
import { useI18n } from "./i18n";

export function AskBox({ refEl, askable, open, setOpen, to, setTo, text, setText, onAsk }: {
  refEl: RefObject<HTMLElement>; askable: string[]; open: boolean; setOpen: (v: boolean) => void;
  to: string; setTo: (v: string) => void; text: string; setText: (v: string) => void; onAsk: () => void;
}) {
  const { t } = useI18n();
  return (
    <section className="rp-ask" ref={refEl}>
      {!open ? <button className="small" onClick={() => setOpen(true)}>{t("rp.askOpen")}</button> : (
        <div className="gate-card ask-card">
          <b>{t("run.askTitle")}</b>
          <p className="small muted">{t("run.askHelp")}</p>
          {(askable.length > 1 || askable[0] !== "") && (
            <label className="row small">
              {t("run.askTo")}
              <select value={to} onChange={(e) => setTo(e.target.value)}>
                {askable.map((a) => <option key={a} value={a}>{a || t("run.askFlow")}</option>)}
              </select>
            </label>)}
          <GrowingTextarea minRows={2} placeholder={t("run.askPlaceholder")} value={text} aria-label={t("run.askPlaceholder")}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); onAsk(); } }} />
          <div className="row">
            <button className="primary small" disabled={!text.trim()} onClick={onAsk} title="Ctrl+Enter">{t("run.askSend")}</button>
            <button className="small" onClick={() => setOpen(false)}>{t("dialog.cancel")}</button>
          </div>
        </div>)}
    </section>
  );
}

export type ResumePlanData = { reuse: string[]; redo: string[]; changed: string[]; gates: string[] };

export function ResumePlan({ plan, keepEdited, setKeepEdited, input }: {
  plan: ResumePlanData; keepEdited: boolean; setKeepEdited: (v: boolean) => void; input: string;
}) {
  const { t } = useI18n();
  return (
    <div className="rp-plan small" id="rp-plan">
      <div><span className="rp-ok">✓ {t("run.resumeKeep")}</span> {plan.reuse.join(", ") || "—"}</div>
      <div><span className="rp-redo">↻ {t("run.resumeRedo")}</span> {plan.redo.join(", ")}</div>
      {plan.changed.length > 0 && (
        <label className="row small warn-text">
          <input type="checkbox" checked={keepEdited} onChange={(e) => setKeepEdited(e.target.checked)} />
          {t("run.resumeKeepEdited", { names: plan.changed.join(", ") })}
        </label>)}
      {plan.gates.length > 0 && <div className="muted">{t("run.resumeGates", { names: plan.gates.join(", ") })}</div>}
      <div className="muted">{t("rp.sameFolder", { run: input })}</div>
    </div>
  );
}
