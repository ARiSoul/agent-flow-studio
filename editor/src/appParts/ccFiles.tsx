/** A Claude Code flow's files: open, check and save them (over the disk version only when it did
 * not change), watch the disk every POLL_MS while the tab is visible, and the conflict window
 * when the disk changed under edits made here. */
import { useEffect, useRef, useState } from "react";
import { errorText } from "../api";
import { CCConflict } from "../CCConflict";
import { ccDirtyConflict, ccValidation, loadCC, saveCC, stampCC, validateCC, type CCLoaded, type CCProblem, type CCState } from "../ccFlow";
import { useI18n } from "../i18n";
import { localizeServer } from "../i18n/server";
import { ensureLayout, tidy } from "../model";
import type { Doc, Validation } from "../types";
import type { EditorCtx } from "./shared";

export const POLL_MS = 2000;

/** What the editor keeps of the open Claude Code flow besides its doc. */
interface Meta { name: string; stamp: string; readOnly: boolean; problems: CCProblem[]; skillPath: string; root: string }

export function useCCFiles(c: Pick<EditorCtx, "dialog" | "dirty" | "doc" | "flash" | "nodeStyle" | "refreshFlows" | "setSaved" | "t">
  & { show: (d: Doc, v: Validation, keep: boolean) => void }) {
  const { lang } = useI18n();
  const [meta, setMeta] = useState<Meta | null>(null);
  const [conflict, setConflict] = useState<CCLoaded | null>(null);
  const docOf = (l: CCLoaded): Doc => ensureLayout({ spec: l.spec, prompts: {}, side: l.side }, c.nodeStyle);
  // the latest values for the timer and for callers that kept an older closure
  const live = useRef({ c, meta, conflict });
  live.current = { c, meta, conflict };
  const asked = useRef("");  // the disk stamp the person was last asked about
  const saving = useRef(false);  // our own save changes the stamp: the timer waits

  /** Shows a version read from the disk (keep: the selection and the view stay). */
  const apply = (name: string, l: CCLoaded, keep: boolean) => {
    setMeta({ name, stamp: l.stamp, readOnly: l.read_only, problems: l.problems, skillPath: l.skill_path, root: l.root });
    live.current.c.show(docOf(l), ccValidation(l.problems), keep);
  };
  const open = async (name: string) => { asked.current = ""; setConflict(null); apply(name, await loadCC(name), false); };
  const clear = () => { setMeta(null); setConflict(null); };
  const validate = (name: string, doc: Doc): Promise<Validation> | null =>
    meta?.readOnly ? null : validateCC(name, tidy(doc));  // a read-only flow keeps the problems it was read with

  const save = async (force = false, base?: string): Promise<boolean> => {
    const { c: { doc, flash, refreshFlows, setSaved, t }, meta: m } = live.current;
    if (!doc || !m) return false;
    if (m.readOnly) { flash(t("cc.readOnlyNoSave"), true); return false; }
    saving.current = true;
    try {
      const r = await saveCC(m.name, tidy(doc), base ?? m.stamp, force);
      if ("stamp" in r) {
        setMeta((x) => (x && x.name === m.name ? { ...x, stamp: r.stamp } : x));
        live.current.meta = { ...m, stamp: r.stamp };
        setSaved(JSON.stringify(doc));
        flash(t("cc.saved", { name: m.name }));
        refreshFlows();
        return true;
      }
      if ("conflict" in r) { asked.current = r.conflict.stamp; setConflict(r.conflict); return false; }
      if ("readOnly" in r) { flash(t("cc.readOnlyNoSave"), true); return false; }
      flash(localizeServer(r.problem, r.problem.msg, lang), true);
    } catch (e) { flash(errorText(e, t), true); }
    finally { saving.current = false; }
    return false;
  };

  // ---- watch: the disk stamp every POLL_MS while this flow is open and the tab is visible
  const watched = meta?.name ?? null;
  useEffect(() => {
    if (!watched) return;
    const name = watched;
    const mine = () => live.current.meta?.name === name;
    let busy = false;
    const id = window.setInterval(async () => {
      if (busy || saving.current || live.current.conflict || document.visibilityState !== "visible" || !mine()) return;
      busy = true;
      try {
        const disk = await stampCC(name);
        if (!mine() || saving.current || disk === asked.current) return;
        if (ccDirtyConflict(live.current.c.dirty, live.current.meta!.stamp, disk) === "none") return;
        const l = await loadCC(name);
        if (!mine() || saving.current) return;
        const what = ccDirtyConflict(live.current.c.dirty, live.current.meta!.stamp, l.stamp);
        if (what === "reload") apply(name, l, true);
        else if (what === "ask") { asked.current = l.stamp; setConflict(l); }
      } catch { /* the server or the files are busy: the next tick tries again */ }
      finally { busy = false; }
    }, POLL_MS);
    return () => window.clearInterval(id);
  }, [watched]);  // eslint-disable-line react-hooks/exhaustive-deps -- the timer reads `live`

  const conflictWindow = conflict && c.doc && meta && (
    <CCConflict mine={c.doc} disk={docOf(conflict)}
      onDiscard={() => { apply(meta.name, conflict, true); setConflict(null); }}
      onKeep={async () => { if (await save(true, conflict.stamp)) setConflict(null); }}
      onClose={() => setConflict(null)} />);
  const cc: CCState | null = meta && c.doc?.side ? { side: c.doc.side, stamp: meta.stamp, readOnly: meta.readOnly } : null;
  /** The first problem of a read-only flow, in the UI language (the banner's reason). */
  const readOnlyReason = meta?.readOnly ? meta.problems.map((p) => localizeServer(p, p.msg, lang))[0] ?? "" : null;
  return { meta, cc, open, clear, validate, save, conflictWindow, readOnlyReason };
}
