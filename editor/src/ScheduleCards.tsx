/** What the schedules ask of you, shown where you look: missed times (Run once now / Skip), a
 * start that failed, a scheduled run that did not end well, a schedule that keeps skipping — as
 * cards in the Run panel (this flow's) and rows in the Board's "Needs attention" (all); and a
 * short notice when a scheduled run ends well (as the schedule's "Tell me" says). */
import { useCallback, useEffect, useRef, useState } from "react";
import { useI18n } from "./i18n";
import { Card } from "./RunAttention";
import { runApi } from "./runActions";
import { openSchedules } from "./Schedules";
import { momentText, needsYou, type Attention } from "./schedText";

const ra = runApi();
const enc = encodeURIComponent;
const EMPTY: Attention = { missed: [], errors: [], skipping: [], ended: [] };
const changed = () => window.dispatchEvent(new Event("afs:schedules-changed"));

/** GET /api/schedules-attention, again every 15 s and after any change of a schedule. */
export function useScheduleAttention(): [Attention, () => void] {
  const [att, setAtt] = useState<Attention>(EMPTY);
  const load = useCallback(() => {
    fetch("/api/schedules-attention").then((r) => (r.ok ? r.json() : EMPTY))
      .then((d: Attention) => setAtt({ ...EMPTY, ...d, loaded: true })).catch(() => undefined);
  }, []);
  useEffect(() => {
    load();
    const id = window.setInterval(load, 15_000);
    window.addEventListener("afs:schedules-changed", load);
    return () => { window.clearInterval(id); window.removeEventListener("afs:schedules-changed", load); };
  }, [load]);
  return [att, load];
}

/** Run once now, or dismiss (skip the missed times, hide an error or an end). */
export function useScheduleActions(reload: () => void, onStarted?: (flow: string, input: string) => void) {
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = async (sid: string, flow: string) => {
    setBusy(sid); setErr(null);
    try {
      const o = await ra.call<{ input?: string }>(`/api/schedules/${enc(sid)}/run-now`);
      if (o.input) onStarted?.(flow, o.input);
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(null); reload(); changed(); }
  };
  const dismiss = async (sid: string, what: "missed" | "error" | "ended") => {
    setBusy(sid);
    try { await ra.call(`/api/schedules/${enc(sid)}/dismiss`, "POST", { what }); }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(null); reload(); changed(); }
  };
  return { busy, err, run, dismiss };
}

const localeOf = (lang: string) => (lang === "pt" ? "pt-PT" : lang);

/** The cards of the Run panel: this flow's; a link to the Board names the others. */
export function ScheduleCards({ att, reload, flow, onStarted, onOpenRun, onBoard }: {
  att: Attention; reload: () => void; flow: string; onStarted?: (flow: string, input: string) => void;
  onOpenRun?: (input: string) => void; onBoard?: () => void;
}) {
  const { t, lang, tn } = useI18n();
  const locale = localeOf(lang);
  const { busy, err, run, dismiss } = useScheduleActions(reload, onStarted);
  const mine = <T extends { flow: string }>(xs: T[]) => xs.filter((x) => x.flow === flow);
  const missed = mine(att.missed), errors = mine(att.errors), skipping = mine(att.skipping);
  const bad = mine(att.ended).filter((e) => e.status !== "done");
  const others = needsYou(att) - missed.length - errors.length - bad.length;
  if (!missed.length && !errors.length && !skipping.length && !bad.length && others <= 0) return null;
  const now = Date.now() / 1000;
  return (
    <div className="sched-cards">
      {missed.map((m) => {
        const name = m.title || m.flow;
        return (
          <Card key={`m-${m.schedule}`} tone="decide" icon="⏱" title={t("sched.missedTitle", { name })} label={t("sched.missedTitle", { name })}
            meta={t("sched.missedMeta", { n: m.count, when: momentText(m.last, now, t, locale) })} ask={tn("sched.missedAskN", m.count)}>
            <div className="row">
              <button className="small btn-run" disabled={busy === m.schedule} onClick={() => run(m.schedule, m.flow)}>▶ {t("sched.runOnce")}</button>
              <button className="small" disabled={busy === m.schedule} onClick={() => dismiss(m.schedule, "missed")}>{tn("sched.skipN", m.count)}</button>
              <button className="small link" onClick={() => openSchedules({ flow: m.flow })}>{t("sched.openSchedule")}</button>
            </div>
          </Card>);
      })}
      {errors.map((e) => (
        <Card key={`e-${e.schedule}`} tone="failed" icon="⏱" title={t(e.kind === "notice" ? "sched.noticeTitle" : e.kind === "task" ? "sched.taskTitle" : "sched.errorTitle", { name: e.title || e.flow })}
          label={t(e.kind === "notice" ? "sched.noticeTitle" : e.kind === "task" ? "sched.taskTitle" : "sched.errorTitle", { name: e.title || e.flow })} meta={e.ts ? momentText(e.ts, now, t, locale) : undefined}
          ask={e.message ?? ""}>
          <div className="row">
            <button className="small" onClick={() => openSchedules({ flow: e.flow })}>{t("sched.openSchedule")}</button>
            <button className="small" disabled={busy === e.schedule} onClick={() => dismiss(e.schedule, "error")}>{t("sched.dismiss")}</button>
          </div>
        </Card>))}
      {bad.map((e) => (
        <Card key={`b-${e.schedule}`} tone="failed" icon="⏱" title={t("sched.badTitle", { name: e.title || e.flow })}
          label={t("sched.badTitle", { name: e.title || e.flow })} meta={momentText(e.ended, now, t, locale)}
          ask={e.message || t(`run.status.${e.status}` as never)}>
          <div className="row">
            {onOpenRun && <button className="small" onClick={() => { onOpenRun(e.input); void dismiss(e.schedule, "ended"); }}>{t("sched.openRun")}</button>}
            <button className="small" disabled={busy === e.schedule} onClick={() => dismiss(e.schedule, "ended")}>{t("sched.dismiss")}</button>
          </div>
        </Card>))}
      {skipping.map((s) => (
        <Card key={`s-${s.schedule}`} tone="paused" icon="⏱" title={t("sched.skippingTitle", { name: s.title || s.flow })}
          ask={t("sched.keepsSkipping", { n: s.skips })}>
          <div className="row"><button className="small" onClick={() => openSchedules({ flow: s.flow })}>{t("sched.openSchedule")}</button></div>
        </Card>))}
      {others > 0 && <p className="small muted sched-others">{tn("sched.othersNeed", others)}
        {onBoard && <> · <button className="link small" onClick={onBoard}>{t("sched.openBoard")}</button></>}</p>}
      {err && <p className="field-err small" role="alert">{err}</p>}
    </div>
  );
}

/** The rows of the Board's "Needs attention" (after the runs that wait for you): every flow's. */
export function MissedRows({ att, reload, onOpenRun }: { att: Attention; reload: () => void; onOpenRun?: (flow: string, input: string) => void }) {
  const { t, lang, tn } = useI18n();
  const locale = localeOf(lang);
  const { busy, run, dismiss } = useScheduleActions(reload);
  const now = Date.now() / 1000;
  return <>
    {att.missed.map((m) => (
      <li key={`missed-${m.schedule}`} className="board-item warn sched-missed">
        <button className="board-item-main" onClick={() => openSchedules({ flow: m.flow })} title={t("sched.openSchedule")}>
          <span className="board-item-glyph" aria-hidden="true">⏱</span>
          <span className="board-item-text">
            <span className="board-item-title" title={t("sched.missedTitle", { name: m.title || m.flow })}>{t("sched.missedTitle", { name: m.title || m.flow })}</span>
            <span className="board-item-state">{t("sched.missedMeta", { n: m.count, when: momentText(m.last, now, t, locale) })}</span>
          </span>
        </button>
        <div className="sched-row-actions">
          <button className="small btn-run" disabled={busy === m.schedule} onClick={() => run(m.schedule, m.flow)}
            aria-label={`${t("sched.runOnce")}: ${m.title || m.flow}`}>▶ {t("sched.runOnce")}</button>
          <button className="small" disabled={busy === m.schedule} onClick={() => dismiss(m.schedule, "missed")}
            aria-label={`${tn("sched.skipN", m.count)}: ${m.title || m.flow}`}>{tn("sched.skipN", m.count)}</button>
        </div>
      </li>))}
    {att.errors.map((e) => (
      <li key={`err-${e.schedule}`} className="board-item failed sched-error">
        <button className="board-item-main" onClick={() => openSchedules({ flow: e.flow })} title={e.message ?? ""}>
          <span className="board-item-glyph" aria-hidden="true">✕</span>
          <span className="board-item-text">
            <span className="board-item-title">{t(e.kind === "notice" ? "sched.noticeTitle" : e.kind === "task" ? "sched.taskTitle" : "sched.errorTitle", { name: e.title || e.flow })}</span>
            <span className="board-item-state">{e.message}</span>
          </span>
        </button>
        <button className="small" onClick={() => dismiss(e.schedule, "error")}
          aria-label={`${t("sched.dismiss")}: ${e.title || e.flow}`}>{t("sched.dismiss")}</button>
      </li>))}
    {att.ended.filter((e) => e.status !== "done").map((e) => (
      <li key={`end-${e.schedule}`} className="board-item failed sched-bad">
        <button className="board-item-main" onClick={() => { onOpenRun?.(e.flow, e.input); void dismiss(e.schedule, "ended"); }}>
          <span className="board-item-glyph" aria-hidden="true">✕</span>
          <span className="board-item-text">
            <span className="board-item-title">{t("sched.badTitle", { name: e.title || e.flow })}</span>
            <span className="board-item-state">{momentText(e.ended, now, t, locale)}</span>
          </span>
        </button>
        <button className="small" onClick={() => dismiss(e.schedule, "ended")}
          aria-label={`${t("sched.dismiss")}: ${e.title || e.flow}`}>{t("sched.dismiss")}</button>
      </li>))}
  </>;
}

/** A short notice when a scheduled run ends well ("Tell me: every time"): told once, then seen
 * (held back while a window is open). Runs that did not end well stay as cards. */
export function useScheduleNotices(att: Attention, flash: (text: string, bad?: boolean) => void) {
  const { t } = useI18n();
  const told = useRef(new Set<string>());
  useEffect(() => {
    if (!att.loaded || document.querySelector(".modal-shell")) return;
    for (const e of att.ended) {
      if (e.status !== "done" || told.current.has(e.id)) continue;
      told.current.add(e.id);
      flash(t("sched.toastDone", { name: e.title || e.flow }));
      void ra.call(`/api/schedules/${enc(e.schedule)}/dismiss`, "POST", { what: "ended" }).catch(() => undefined);
    }
  }, [att, flash, t]);
}
