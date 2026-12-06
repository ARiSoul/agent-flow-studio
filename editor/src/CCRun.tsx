/** "Run in Claude Code": the studio does not run a Claude Code flow. It gives the command
 * (`/<flow> key=value …`) to paste in a Claude Code session in the flow's root, or opens a terminal
 * there with `claude` and the command. The same body is a window (the top bar) and a section of
 * the flow's properties; the Board's ▶ copies the command with no inputs. */
import { useEffect, useState } from "react";
import { ccRunCommand, ccTerminal, type CCInput } from "./ccFlow";
import { useI18n } from "./i18n";
import { Modal } from "./Modal";
import type { T } from "./i18n";

type Values = Record<string, string | number | boolean>;

const firstValues = (inputs: Record<string, CCInput>): Values => Object.fromEntries(Object.entries(inputs)
  .filter(([, x]) => x.default !== undefined && x.default !== null)
  .map(([k, x]) => [k, x.default as string | number | boolean]));

/** Copies a text; false when the browser does not let the page (the caller shows the text). */
export async function copyText(text: string): Promise<boolean> {
  try { await navigator.clipboard.writeText(text); return true; } catch { return false; }
}

/** The Board's ▶: the command with no inputs (Claude Code asks for the missing ones). */
export async function copyRunCommand(name: string, t: T, flash: (text: string, bad?: boolean) => void) {
  try {
    const { command } = await ccRunCommand(name);
    flash(await copyText(command) ? t("cc.commandCopied", { command }) : t("cc.commandIs", { command }));
  } catch (e) { flash(String((e as Error).message ?? e), true); }
}

export function CCRunBody({ name, inputs }: { name: string; inputs: Record<string, CCInput> }) {
  const { t } = useI18n();
  const [values, setValues] = useState<Values>(() => firstValues(inputs));
  const [cmd, setCmd] = useState<{ command: string; cwd: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState("");
  useEffect(() => {
    let gone = false;
    const id = setTimeout(() => ccRunCommand(name, values)
      .then((r) => { if (!gone) { setCmd(r); setErr(null); } })
      .catch((e) => { if (!gone) setErr(String((e as Error).message ?? e)); }), 200);
    return () => { gone = true; clearTimeout(id); };
  }, [name, values]);
  const set = (k: string, v: string | number | boolean | null) => setValues((x) => {
    const n = { ...x };
    if (v === null || v === "") delete n[k]; else n[k] = v;
    return n;
  });
  const missing = Object.entries(inputs).filter(([k, x]) => !x.optional && (values[k] === undefined || values[k] === "")).map(([k]) => k);
  return (
    <div className="cc-run">
      <p className="muted small">{t("cc.runHint")}</p>
      {Object.entries(inputs).map(([k, x]) => (
        <label key={k} className="field">
          <span className="field-label">{k}{x.optional ? <span className="muted"> · {t("app.optional")}</span> : null}</span>
          {x.type === "bool"
            ? <input type="checkbox" checked={values[k] === true} onChange={(e) => set(k, e.target.checked)} />
            : x.type === "choice"
            ? <select value={String(values[k] ?? "")} onChange={(e) => set(k, e.target.value)}>
                <option value="">—</option>
                {(x.options ?? []).map((o) => <option key={o} value={o}>{o}</option>)}
              </select>
            : <input type={x.type === "number" ? "number" : "text"} value={String(values[k] ?? "")}
                onChange={(e) => set(k, x.type === "number" && e.target.value !== "" ? Number(e.target.value) : e.target.value)} />}
          {x.description && <span className="field-hint">{x.description}</span>}
        </label>))}
      {missing.length > 0 && <p className="muted small">{t("cc.runMissing", { inputs: missing.join(", ") })}</p>}
      <div className="field">
        <span className="field-label">{t("cc.command")}</span>
        <code className="cc-command" aria-label={t("cc.command")}>{cmd?.command ?? "…"}</code>
        {cmd && <span className="field-hint">{t("cc.runIn", { path: cmd.cwd })}</span>}
      </div>
      {err && <p className="field-err">{err}</p>}
      <div className="row">
        <button className="btn-run" disabled={!cmd} onClick={async () => {
          if (!cmd) return;
          setNote(await copyText(cmd.command) ? t("cc.copied") : t("cc.copyByHand"));
        }}>{t("cc.copyCommand")}</button>
        <button disabled={!cmd} title={t("cc.terminalTitle")} onClick={() => ccTerminal(name, values)
          .then(() => setNote(t("cc.terminalOpened")))
          .catch((e) => setNote(String((e as Error).message ?? e)))}>{t("cc.openTerminal")}</button>
      </div>
      <p className="small" role="status" aria-live="polite">{note}</p>
    </div>
  );
}

export function CCRunWindow({ name, inputs, onClose }: { name: string; inputs: Record<string, CCInput>; onClose: () => void }) {
  const { t } = useI18n();
  return <Modal title={t("cc.runTitle")} meta={name} onClose={onClose}>
    <CCRunBody name={name} inputs={inputs} />
  </Modal>;
}
