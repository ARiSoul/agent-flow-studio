/** A Claude Code flow's files: open, check and save them (over the disk version only when it did
 * not change), watch the disk every POLL_MS while the tab is visible, and the conflict window
 * when the disk changed under edits made here. */
import { useEffect, useRef, useState } from "react";
import { errorText } from "../api";
import { CCConflict } from "../CCConflict";
import { ccMergeAgents, ccMergeBase, ccPollDecision, ccPollFresh, ccValidation, loadCC, saveCC, stampCC, validateCC, type CCAgentInfo, type CCLoaded, type CCProblem, type CCState } from "../ccFlow";
import { useI18n } from "../i18n";
import { localizeServer } from "../i18n/server";
import { ensureLayout, tidy } from "../model";
import type { Doc, Validation } from "../types";
import type { EditorCtx } from "./shared";

export const POLL_MS = 2000;

/** What the editor keeps of the open Claude Code flow besides its doc. */
interface Meta { name: string; stamp: string; readOnly: boolean; problems: CCProblem[]; skillPath: string; root: string; agents: CCAgentInfo[];
  /** Agent name -> its file's hash as read: a Save over a newer file is a conflict. */
  agentBase: Record<string, string>; files: string[] }

export function useCCFiles(c: Pick<EditorCtx, "current" | "dialog" | "dirty" | "doc" | "flash" | "nodeStyle" | "refreshFlows" | "setSaved" | "t">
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
  const saves = useRef(0);  // saves started: a poll result read before one is stale

  /** Shows a version read from the disk (keep: the selection and the view stay). */
  const apply = (name: string, l: CCLoaded, keep: boolean) => {
    if (live.current.c.current !== name) return;  // another flow was opened meanwhile
    const m: Meta = { name, stamp: l.stamp, readOnly: l.read_only, problems: l.problems, skillPath: l.skill_path, root: l.root, agents: l.agents ?? [],
      agentBase: Object.fromEntries((l.agents ?? []).filter((a) => a.hash).map((a) => [a.name, a.hash!])), files: l.agent_files ?? [] };
    live.current.meta = m;
    setMeta(m);
    live.current.c.show(docOf(l), ccValidation(l.problems), keep);
  };
  /** Forgets the open Claude Code flow at once (a switch, a failed open): no save, no poll. */
  const clear = () => { live.current.meta = null; live.current.conflict = null; setMeta(null); setConflict(null); };
  /** Opens a flow; a result for a flow that is no longer the current one is dropped. */
  const open = async (name: string) => {
    clear();
    asked.current = "";
    try { apply(name, await loadCC(name), false); }
    catch (e) { if (live.current.c.current === name) clear(); throw e; }
  };
  /** Reads the open flow again (the studio wrote its files, e.g. the rules); edits here stay. */
  const reload = async () => {
    const m = live.current.meta;
    if (!m) return;
    try {
      const l = await loadCC(m.name);
      if (!live.current.c.dirty) apply(m.name, l, true);
    } catch { /* the next poll tries again */ }
  };
  const validate = (name: string, doc: Doc): Promise<Validation> | null =>
    meta?.readOnly ? null : validateCC(name, tidy(doc));  // a read-only flow keeps the problems it was read with

  const save = async (force = false, base?: string): Promise<boolean> => {
    const { c: { doc, flash, refreshFlows, setSaved, t }, meta: m } = live.current;
    // only the open flow's own doc goes to its files (never a doc of another flow)
    if (!doc || !m || m.name !== live.current.c.current || !doc.side || doc.spec.name !== m.name) return false;
    if (m.readOnly) { flash(t("cc.readOnlyNoSave"), true); return false; }
    saving.current = true;
    saves.current++;
    try {
      const r = await saveCC(m.name, tidy(doc), base ?? m.stamp, force, m.agentBase);
      if ("stamp" in r) {
        const agentBase = ccMergeBase(m.agentBase, r.agent_base);
        const agents = ccMergeAgents(m.agents, r.agents);
        const files = r.agent_files ?? m.files;
        setMeta((x) => (x && x.name === m.name ? { ...x, stamp: r.stamp, agentBase, agents, files } : x));
        live.current.meta = { ...m, stamp: r.stamp, agentBase, agents, files };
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
    let busy = false;
    const id = window.setInterval(async () => {
      const tick = { name, saves: saves.current };
      const fresh = () => !live.current.conflict && ccPollFresh(tick, { name: live.current.meta?.name ?? null,
        current: live.current.c.current, saves: saves.current, saving: saving.current });
      const decide = (disk: string) => ccPollDecision(live.current.c.dirty, live.current.meta!.stamp, disk, asked.current);
      if (busy || document.visibilityState !== "visible" || !fresh()) return;
      busy = true;
      try {
        const disk = await stampCC(name);
        if (!fresh() || decide(disk) === "none") return;
        const l = await loadCC(name);
        if (!fresh()) return;
        const what = decide(l.stamp);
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
  const cc: CCState | null = meta && c.doc?.side
    ? { side: c.doc.side, stamp: meta.stamp, readOnly: meta.readOnly, name: meta.name, agents: meta.agents, files: meta.files } : null;
  /** The first problem of a read-only flow, in the UI language (the banner's reason). */
  const readOnlyReason = meta?.readOnly ? meta.problems.map((p) => localizeServer(p, p.msg, lang))[0] ?? "" : null;
  return { meta, cc, open, clear, reload, validate, save, conflictWindow, readOnlyReason };
}
