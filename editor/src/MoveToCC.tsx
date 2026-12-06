// "Move to Claude Code…": turns a studio flow into a Claude Code flow (agent files + a skill) in
// one root of the workspace. It shows the plan (files, what is lost, the `if` → `when` table),
// nothing is written until "Move". The studio flow stays as a marker (`moved_to`).
import { useEffect, useState } from "react";
import { applyMove, planMove, relPath, type MoveFailure, type MoveMsg, type MovePlan } from "./ccMove";
import { useI18n } from "./i18n";
import { localizeServer } from "./i18n/server";
import { Modal } from "./Modal";

export function MoveToCC({ flow, roots, onMoved, onClose }: {
  flow: string; roots: string[]; onMoved: (name: string) => void; onClose: () => void;
}) {
  const { t, lang } = useI18n();
  const [root, setRoot] = useState(roots[0] ?? "");
  const [plan, setPlan] = useState<MovePlan | null>(null);
  const [error, setError] = useState<MoveFailure | null>(null);  // of the plan or of the move
  const [busy, setBusy] = useState(false);
  const say = (m: MoveMsg) => localizeServer(m, m.msg, lang);

  useEffect(() => {
    let live = true;
    setPlan(null); setError(null);
    planMove(flow, root)
      .then((r) => { if (!live) return; if ("plan" in r) setPlan(r.plan); else setError(r.error); })
      .catch((e) => { if (live) setError({ code: "", msg: String(e?.message ?? e) }); });
    return () => { live = false; };
  }, [flow, root]);

  const move = async () => {
    setBusy(true); setError(null);
    try {
      const r = await applyMove(flow, root);
      if ("error" in r) {
        setError(r.error);
        planMove(flow, root).then((p) => { if ("plan" in p) setPlan(p.plan); }).catch(() => undefined);  // the tags are current
      } else onMoved(r.name);
    } catch (e) { setError({ code: "", msg: String((e as Error)?.message ?? e) }); }
    setBusy(false);
  };
  const taken = plan?.files.some((f) => f.exists) ?? false;
  const badName = plan?.lost.some((m) => m.code === "cc.move_name") ?? false;
  const why = !plan ? "" : plan.problems.length ? t("ccmove.blockedProblems") : badName ? t("ccmove.blockedName")
    : taken ? t("ccmove.blockedExists") : "";
  const blocked = !plan || why !== "";
  const errText = error && (error.private_terms
    ? t("loc.blocked", { terms: error.private_terms.join(", ") })
    : `${say(error)}${error.paths?.length && !error.code.endsWith("move_exists") ? `: ${error.paths.map(relPath).join(", ")}` : ""}`);

  return (
    <Modal title={t("ccmove.title", { name: flow })} onClose={onClose} wide className="cc-move" live={plan ? t("ccmove.ready") : ""}
      foot={<>
        {why && <span className="cc-move-why" role="status">{why}</span>}
        <span className="grow" />
        <button onClick={onClose}>{t("ccmove.cancel")}</button>
        <button className="primary" disabled={blocked || busy} onClick={move}>{t("ccmove.move")}</button>
      </>}>
      <div className="cc-move-body">
        <p>{t("ccmove.intro")}</p>
        <p className="cc-move-note">{t("ccmove.permissions")}</p>
        {roots.length > 1 && <label className="field">
          <span className="field-label">{t("ccmove.root")}</span>
          <select value={root} onChange={(e) => setRoot(e.target.value)}>
            {roots.map((r) => <option key={r} value={r}>{r}</option>)}
          </select></label>}
        {error && <div className="cc-move-error" role="alert">{errText}</div>}
        {!plan && !error && <p className="muted">{t("ccmove.loading")}</p>}
        {plan && <>
          <h3 className="cc-move-h">{t("ccmove.skill")}</h3>
          <p><code>/{plan.skill_name}</code></p>
          <h3 className="cc-move-h">{t("ccmove.files")}</h3>
          <ul className="cc-move-files">
            {plan.files.map((f) => <li key={f.path}><code>{relPath(f.path)}</code>
              {f.exists && <span className="tag warn"> {t("ccmove.exists")}</span>}</li>)}
          </ul>
          {plan.problems.length > 0 && <>
            <h3 className="cc-move-h">{t("ccmove.problems")}</h3>
            <ul className="cc-move-problems">{plan.problems.map((m, i) => <li key={i}>{say(m)}</li>)}</ul></>}
          {plan.lost.length > 0 && <>
            <h3 className="cc-move-h">{t("ccmove.lost")}</h3>
            <ul className="cc-move-lost">{plan.lost.map((m, i) => <li key={i}>{say(m)}</li>)}</ul></>}
          {plan.info.length > 0 && <>
            <h3 className="cc-move-h">{t("ccmove.info")}</h3>
            <ul className="cc-move-info">{plan.info.map((m, i) => <li key={i}>{say(m)}</li>)}</ul></>}
          {plan.when_from_if.length > 0 && <>
            <h3 className="cc-move-h">{t("ccmove.when")}</h3>
            <p className="muted small">{t("ccmove.whenHint")}</p>
            <table className="cc-move-when"><thead><tr>
              <th>{t("ccmove.link")}</th><th>{t("ccmove.if")}</th><th>{t("ccmove.whenCol")}</th></tr></thead>
            <tbody>{plan.when_from_if.map((w, i) => <tr key={i}>
              <td>{w.edge}</td><td><code>{w.if}</code></td><td>{w.when}</td></tr>)}</tbody></table></>}
        </>}
      </div>
    </Modal>);
}
