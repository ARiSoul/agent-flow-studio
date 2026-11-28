/** The Schedules window: the schedules of this workspace (list) and one schedule (detail): when it
 * runs, where its inputs come from, its environment and what to tell you. A schedule runs while
 * the studio is open; a time that passes while it is closed waits for you (Run now / Skip). */
import { Fragment, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, errorText, SERVER_OUTDATED } from "./api";
import { useDialog } from "./Dialog";
import { useI18n } from "./i18n";
import { localizeServer, type ServerMsg } from "./i18n/server";
import { Modal } from "./Modal";
import { formValue, sendValue, ValueField, type FormVal } from "./RunForm";
import { MoreMenu } from "./RunParts";
import { ApiError, runApi } from "./runActions";
import { blankWhen, DAYS, dayName, describeCron, momentText, outcomeKey, saveBody, sourceKind, stable, whenText,
  type InputSource, type NoticeAction, type Schedule, type When } from "./schedText";
import type { FlowRaw, FlowSummary } from "./types";
import { shortPath } from "./Workspaces";
import { typeTag } from "./nodes";

type Env = { name: string; kind: string };
type ListData = { schedules: Schedule[]; file: string; environments: Env[]; default_env: string | null;
  workspace?: string; system_folder?: string;
  /** Entries of the file that are not valid schedules: kept as they are, listed apart. */
  broken?: { id: string; error: string }[] };
type Problem = ServerMsg & { msg: string };
const ra = runApi();
const enc = encodeURIComponent;

/** Opens the window from anywhere (the Run panel, Flow properties, the Flow menu, the Board). */
export function openSchedules(detail: { flow?: string; inputs?: Record<string, unknown> } = {}) {
  window.dispatchEvent(new CustomEvent("afs:open-schedules", { detail }));
}

/** Other parts refresh what they show of the schedules (Flow properties, the Board). */
const changed = () => window.dispatchEvent(new Event("afs:schedules-changed"));

/** The schedules of this workspace (or one flow), kept fresh after any change in the window. */
export function useSchedules(flow?: string): Schedule[] {
  const [items, setItems] = useState<Schedule[]>([]);
  useEffect(() => {
    let live = true;
    const load = () => fetch(`/api/schedules${flow ? `?flow=${enc(flow)}` : ""}`).then((r) => (r.ok ? r.json() : { schedules: [] }))
      .then((d: { schedules?: Schedule[] }) => live && setItems(d.schedules ?? [])).catch(() => undefined);
    load();
    const id = window.setInterval(load, 60_000);  // the next time moves on
    window.addEventListener("afs:schedules-changed", load);
    return () => { live = false; window.clearInterval(id); window.removeEventListener("afs:schedules-changed", load); };
  }, [flow]);
  return items;
}

/** One line on a flow's schedule ("Daily at 08:00 · next tomorrow 08:00") and the button to edit it. */
export function ScheduleLine({ flow }: { flow: string }) {
  const { t, lang } = useI18n();
  const items = useSchedules(flow);
  const locale = lang === "pt" ? "pt-PT" : lang;
  const now = Date.now() / 1000;
  return (
    <div className="sched-line small">
      <span className="grow">{items.length === 0 ? <span className="muted">{t("sched.summaryNone")}</span>
        : items.map((s) => <span key={s.id} className="sched-line-item">⏱ {s.enabled && s.next
          ? t("sched.summary", { when: whenText(s.when, t, locale), next: momentText(s.next, now, t, locale) })
          : t("sched.summaryPaused", { when: whenText(s.when, t, locale) })}</span>)}</span>
      <button className="small" onClick={() => openSchedules({ flow })}>{t("sched.edit")}</button>
    </div>
  );
}

const blank = (flow: string, env: string | null): Schedule => ({
  id: "", flow, title: "", enabled: true, mode: "studio", env, when: blankWhen(), inputs: {}, missed: "ask", notice: "problems",
});

export function Schedules({ flow: startFlow, prefill, onClose, onOpenFlow }: {
  flow?: string; prefill?: Record<string, unknown>; onClose: () => void;
  /** "Open Flow properties" on a flow with auto autonomy. */
  onOpenFlow?: (flow: string) => void;
}) {
  const { t, lang, tOr, tn } = useI18n();
  const dialog = useDialog();
  const locale = lang === "pt" ? "pt-PT" : lang;
  const [data, setData] = useState<ListData | null>(null);
  const [flows, setFlows] = useState<FlowSummary[]>([]);
  const [sel, setSel] = useState<string | null>(null);  // null + form = a new one
  const [form, setForm] = useState<Schedule | null>(null);
  const [saved, setSaved] = useState<string>("");  // the form as last loaded/saved (dirty check)
  const [spec, setSpec] = useState<{ flow: string; spec: FlowRaw } | null>(null);
  const [values, setValues] = useState<Record<string, FormVal>>({});
  const [problems, setProblems] = useState<Problem[]>([]);
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<number[]>([]);
  const [now, setNow] = useState(Date.now() / 1000);
  const first = useRef(true);
  const newId = useRef<string | null>(null);  // the id a new schedule gets (shown in the review)  // the first load picks a schedule, unless you picked one already

  const reload = useCallback(async () => {
    const r = await fetch(`/api/schedules`);
    // a server started before the schedules existed: say so (never a blank window)
    if (r.status === 404) throw new Error(SERVER_OUTDATED);
    if (!r.ok) throw new Error(r.statusText);
    const d = await r.json() as ListData;
    setData(d);
    return d;
  }, []);

  const show = useCallback((s: Schedule | null, d?: ListData) => {
    setSel(s?.id || null);
    setForm(s ? structuredClone(s) : null);
    setSaved(s ? stable(saveBody(s)) : "");
    setProblems([]); setMsg(null);
    void d;
  }, []);

  // first load: the list, the flows; opened from a flow: its schedule, or a new one prefilled
  useEffect(() => {
    (async () => {
      const [d, fl] = await Promise.all([reload(), api.flows().catch(() => [] as FlowSummary[])]);
      setFlows(fl);
      if (!first.current) return;
      first.current = false;
      const mine = startFlow ? d.schedules.find((s) => s.flow === startFlow) : d.schedules[0];
      if (startFlow && (!mine || prefill)) {
        const s = blank(startFlow, d.default_env);
        setSel(null); setForm(s); setSaved(""); return;
      }
      if (mine) show(mine);
    })().catch((e) => setMsg({ text: errorText(e, t), bad: true }));
  }, [reload, show, startFlow, prefill]);

  // the flow of the form: its inputs
  useEffect(() => {
    if (!form?.flow) { setSpec(null); return; }
    let live = true;
    api.load(form.flow).then((d) => {
      if (!live) return;
      setSpec({ flow: form.flow, spec: d.spec });
      const fresh = !sel && prefill;
      setValues(Object.fromEntries(Object.entries(d.spec.inputs ?? {}).map(([n, x]) => {
        const src = form.inputs[n];
        return [n, formValue(x, fresh && n in prefill! ? prefill![n] : src && src.flow == null ? src.value : x.default)];
      })));
    }).catch(() => live && setSpec(null));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [form?.flow, sel]);

  // the next times, as the rule is edited
  const whenKey = form ? JSON.stringify(form.when) : "";
  useEffect(() => {
    if (!form) return;
    const id = setTimeout(() => {
      ra.call<{ times: number[]; now: number }>("/api/schedules/preview", "POST", { when: form.when, anchor: form.anchor })
        .then((r) => { setPreview(r.times); setNow(r.now); }).catch(() => setPreview([]));
    }, 250);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [whenKey]);

  // the inputs as the API takes them: fixed values from the typed fields, or a flow's output
  const body = useMemo(() => {
    if (!form) return null;
    if (spec?.flow !== form.flow) return saveBody(form);  // its flow is still loading
    const inputs: Schedule["inputs"] = {};
    for (const [n, x] of Object.entries(spec.spec.inputs ?? {})) {
      const src = form.inputs[n];
      if (src?.flow != null) { inputs[n] = { flow: src.flow, output: src.output }; continue; }
      if (src?.connector != null) {
        const { value: _v, flow: _f, output: _o, ...read } = src;
        inputs[n] = { ...read, params: read.params ?? {}, match: read.match || undefined };
        continue;
      }
      if (x.type === "file") continue;
      const v = sendValue(x, values[n] ?? formValue(x, x.default));
      // the flow's own default needs no value here (the run takes it): not a change either
      const isDefault = x.default != null && JSON.stringify(v.value) === JSON.stringify(x.default);
      if (v.value !== undefined && !(isDefault && !src)) inputs[n] = { value: v.value };
    }
    return { ...saveBody(form), inputs };
  }, [form, values, spec]);
  const dirty = !!body && stable(body) !== saved;
  useEffect(() => { if (dirty) setMsg((m) => (m && !m.bad ? null : m)); }, [dirty]);  // "Saved." is no longer true
  const isNew = !!form && !sel;

  const set = (p: Partial<Schedule>) => setForm((f) => (f ? { ...f, ...p } : f));
  const setWhen = (p: Partial<When>) => {
    setForm((f) => (f ? { ...f, when: { ...f.when, ...p } } : f));
    setProblems((xs) => xs.filter((x) => partOf(x) !== "when"));  // a changed rule is checked again on save
    setMsg((m) => (m?.bad ? null : m));
  };

  /** The two changes to this computer or to another service ask first, with exactly what. */
  const reviewTask = (s: Schedule) => dialog.confirm({ title: t("sched.reviewTitle"), ok: t("sched.reviewOk"), wide: true,
    body: <Review task={{ flow: flowTitle(s.flow), rule: whenText(s.when, t, locale),
      name: s.system_task ?? `\\AgentFlowStudio\\${data?.workspace ?? "studio"}-${s.id}`, folder: data?.system_folder ?? "" }}
      message={null} example={exampleValues(s.title || flowTitle(s.flow), s.flow)} /> });
  const savedOne = data?.schedules.find((x) => x.id === sel);
  const noticeChanged = !!form?.notice_action && (!savedOne?.notice_approved
    || stable(savedOne?.notice_action) !== stable(form.notice_action));
  const save = async () => {
    if (!body || !form) return;
    const was = savedOne;
    const register = form.mode === "system" && form.enabled && (!was || was.mode !== "system"
      || stable(was.when) !== stable(form.when) || was.system !== "registered");
    const approve = !!form.notice_action && noticeChanged;
    // a new schedule gets its id now, so the review names the real Windows task
    const id = sel ?? (newId.current ??= freshId(new Set((data?.schedules ?? []).map((x) => x.id))));
    if (register || approve) {
      const ok = await dialog.confirm({ title: t("sched.reviewTitle"), ok: t("sched.reviewOk"), wide: true,
        body: <Review task={register ? { flow: flowTitle(form.flow), rule: whenText(form.when, t, locale),
          name: `\\AgentFlowStudio\\${data?.workspace ?? "studio"}-${id}`, folder: data?.system_folder ?? "" } : null}
          message={approve ? form.notice_action! : null}
          example={exampleValues(form.title || flowTitle(form.flow), form.flow)} /> });
      if (!ok) return;
    }
    setBusy(true); setProblems([]); setMsg(null);
    try {
      const s = await ra.call<Schedule & { system_error?: Problem }>(`/api/schedules/${enc(id)}`, "PUT",
        { ...body, lang, ...(sel ? {} : { create: true }), ...(register ? { register: true } : {}), ...(approve ? { approve_notice: true } : {}) });
      newId.current = null;
      await reload();
      show(s);
      changed();
      setMsg(s.system_error ? { text: localizeServer(s.system_error, s.system_error.msg, lang), bad: true } : { text: t("sched.saved") });
    } catch (e) {
      const d = e instanceof ApiError ? (e.detail as { problems?: Problem[] } | undefined) : undefined;
      if (d?.problems) {
        setProblems(d.problems);
        setMsg({ text: t("sched.notSaved"), bad: true });
        setTimeout(() => document.querySelector(".scheds .sched-problems")?.scrollIntoView({ block: "center", behavior: "smooth" }), 50);
      }
      else setMsg({ text: String(e instanceof Error ? e.message : e), bad: true });
    } finally { setBusy(false); }
  };
  const revert = () => { const s = data?.schedules.find((x) => x.id === sel); if (s) show(s); };
  const remove = async () => {
    if (!sel || !(await dialog.confirm({ title: t("sched.deleteTitle"), message: t("sched.deleteMessage"), ok: t("sched.delete"), danger: true }))) return;
    await ra.call(`/api/schedules/${enc(sel)}`, "DELETE");
    const d = await reload();
    changed();
    show(d.schedules[0] ?? null);
  };
  const runNow = async () => {
    if (!sel) return;
    setBusy(true);
    try {
      const o = await ra.call<{ outcome: string; input?: string }>(`/api/schedules/${enc(sel)}/run-now`);
      setMsg({ text: t(o.outcome === "queued" ? "sched.nowQueued" : "sched.nowStarted", { run: o.input ?? "" }) });
      changed();
      const d = await reload();
      const s = d.schedules.find((x) => x.id === sel);
      if (s) { setForm((f) => (f ? { ...f, last: s.last, next: s.next, missed_times: s.missed_times } : f)); }
    } catch (e) { setMsg({ text: e instanceof Error ? e.message : String(e), bad: true }); }
    finally { setBusy(false); }
  };
  const registerTask = async () => {
    if (!sel || !savedOne || !(await reviewTask(savedOne))) return;
    setBusy(true);
    try {
      const s = await ra.call<Schedule & { system_error?: Problem }>(`/api/schedules/${enc(sel)}`, "PUT",
        { ...saveBody(savedOne), lang, register: true });
      await reload(); show(s); changed();
      setMsg(s.system_error ? { text: localizeServer(s.system_error, s.system_error.msg, lang), bad: true } : { text: t("sched.taskDone") });
    } finally { setBusy(false); }
  };
  const togglePause = async () => {
    if (!form || !sel) return;
    if (form.mode === "system" && !form.enabled && savedOne && !(await reviewTask(savedOne))) return;  // Resume makes the task again
    const s = await ra.call<Schedule>(`/api/schedules/${enc(sel)}`, "PUT", { ...saveBody(data!.schedules.find((x) => x.id === sel)!),
      enabled: !form.enabled, lang, ...(form.mode === "system" && !form.enabled ? { register: true } : {}) });
    await reload(); show(s); changed();
  };
  const confirmSwitch = async () => !dirty || dialog.confirm({
    title: t("modal.discardTitle"), message: t("modal.discardMessage"), ok: t("modal.discard"), danger: true });

  const envs = data?.environments ?? [];
  const envKind = envs.find((e) => e.name === (form?.env ?? data?.default_env))?.kind;
  const flowTitle = (name: string) => flows.find((f) => f.name === name)?.title || name;
  const autoProblem = problems.some((p) => p.code === "schedule.auto_flow");
  const whenProblems = problems.filter((p) => partOf(p) === "when");
  const skipMissed = async () => {
    if (!sel) return;
    await ra.call(`/api/schedules/${enc(sel)}/dismiss`, "POST", { what: "missed" });
    const d = await reload();
    const s = d.schedules.find((x) => x.id === sel);
    setForm((f) => (f ? { ...f, missed_times: s?.missed_times ?? null } : f));
    changed();
  };

  const foot = form && <>
    <button className="primary" disabled={busy || !dirty} onClick={save}>{t("sched.save")}</button>
    {!isNew && <button disabled={busy || !dirty} onClick={revert}>{t("modal.revert")}</button>}
    {msg && <span className={`msg${msg.bad ? " bad" : ""}`} title={msg.text}>{msg.text}</span>}
    <span className="grow" />
    {!isNew && sel && <MoreMenu label={t("sched.moreFor", { name: form.title || flowTitle(form.flow) })} className="lib-more" items={[
      { label: t("sched.duplicate"), onSelect: () => { setSel(null); setForm({ ...form, id: "", title: form.title ? `${form.title} 2` : "" }); setSaved(""); } },
      { kind: "sep" },
      { label: t("sched.delete"), danger: true, onSelect: remove },
    ]}>⋯ {t("libm.more")}</MoreMenu>}
  </>;

  const inputsOf = spec?.flow === form?.flow ? Object.entries(spec?.spec.inputs ?? {}) : [];
  return (
    <Modal title={t("sched.title")} meta={t("sched.meta")} metaTitle={data ? `${shortPath(data.file)}\n${data.file}` : undefined}
      onClose={onClose} dirty={dirty} className="conns scheds" foot={foot} live={msg?.text ?? ""}>
      <div className="conns-body">
        <div className="conns-list">
          <button className="small conn-new" onClick={async () => {
            first.current = false;
            if (await confirmSwitch()) { setSel(null); setForm(blank(form?.flow ?? startFlow ?? flows[0]?.name ?? "", data?.default_env ?? null)); setSaved(""); setProblems([]); setMsg(null); }
          }}>+ {t("sched.new")}</button>
          {(data?.schedules ?? []).map((s) => (
            <button key={s.id} className={`conn-item sched-row${sel === s.id ? " on" : ""}`} aria-current={sel === s.id}
              onClick={async () => { first.current = false; if (s.id !== sel && (await confirmSwitch())) show(s); }}>
              <b>{s.title || flowTitle(s.flow)}</b>
              <span className="conn-item-meta">{whenText(s.when, t, locale)}{s.title ? ` · ${flowTitle(s.flow)}` : ""}</span>
              <span className="conn-item-tags">
                <span className={`tag${s.enabled ? " ok" : ""}`}>{t(s.enabled ? "sched.on" : "sched.paused")}</span>
                {s.mode === "system" && <span className="tag sched-closed">{t("sched.tagClosed")}</span>}
                {s.mode === "system" && s.enabled && (s.system === "missing" || s.system === "changed") && (
                  <span className="tag warn">⚠ {t("sched.tagNoTask")}</span>)}
                {s.env && <span className={`tag env-${envs.find((e) => e.name === s.env)?.kind ?? "dev"}`}>{s.env}</span>}
                {s.missed_times && <span className="tag warn">⏱ {t("sched.missedTag", { n: s.missed_times.count })}</span>}
              </span>
            </button>))}
          {data && data.schedules.length === 0 && <p className="muted small sched-empty">{t("sched.none")}</p>}
          {(data?.broken ?? []).map((b) => (
            <div key={b.id} className="conn-item sched-broken" title={b.error}>
              <b>⚠ {t("sched.brokenTitle", { id: b.id })}</b>
              <span className="conn-item-meta">{t("sched.brokenHint")}</span>
              <button className="small link" onClick={async () => {
                if (await dialog.confirm({ title: t("sched.deleteTitle"), message: b.error, ok: t("sched.delete"), danger: true })) {
                  await ra.call(`/api/schedules/${enc(b.id)}`, "DELETE"); await reload(); changed();
                }
              }}>{t("sched.delete")}</button>
            </div>))}
        </div>

        {form ? (
          <div className="conns-form">
            <div className="conn-head">
              {isNew
                ? <label className="field grow"><span className="field-label">{t("sched.flow")}</span>
                  <select value={form.flow} onChange={(e) => set({ flow: e.target.value, inputs: {} })}>
                    {!form.flow && <option value="">{t("sched.pickFlow")}</option>}
                    {flows.filter((f) => f.valid).map((f) => <option key={f.name} value={f.name}>{f.title || f.name}</option>)}
                  </select></label>
                : <h3 className="conn-name">{flowTitle(form.flow)}</h3>}
              <span className="tag">{t(form.mode === "system" ? "sched.alsoClosed" : "sched.inStudio")}</span>
              {!form.enabled && <span className="tag">{t("sched.paused")}</span>}
            </div>

            <Problems items={problems.filter((p) => partOf(p) === "flow")} lang={lang}
              extra={autoProblem && onOpenFlow && <button className="small link" onClick={async () => {
                if (await confirmSwitch()) onOpenFlow(form.flow);
              }}>{t("sched.openFlowProps")}</button>} />
            {!isNew && (
              <div className="conn-status sched-status" role="group" aria-label={t("sched.statusTitle")}>
                <div className="conn-status-row">
                  <span className="conn-status-label">{t("sched.next")}</span>
                  <span className={dirty ? "muted" : ""}>{!form.enabled ? t("sched.pausedNext")
                    : dirty ? `${preview[0] ? momentText(preview[0], now, t, locale) : "—"} ${t("sched.untilSaved")}`
                    : form.next ? momentText(form.next, now, t, locale) : "—"}</span>
                </div>
                {form.missed_times && form.enabled && (
                  <div className="conn-status-row sched-missed-row">
                    <span className="conn-status-label">⏱ {t("sched.missedLabel")}</span>
                    <span>{t("sched.missedMeta", { n: form.missed_times.count, when: momentText(form.missed_times.last, now, t, locale) })}</span>
                    <button className={`small btn-run${envKind === "prod" ? " prod" : ""}`} disabled={busy || dirty} onClick={runNow}>▶ {t("sched.runOnce")}</button>
                    <button className="small" disabled={busy || dirty} onClick={skipMissed}>{tn("sched.skipN", form.missed_times.count)}</button>
                  </div>)}
                <div className="conn-status-row">
                  <span className="conn-status-label">{t("sched.last")}</span>
                  {form.last ? <span className={`conn-test-line ${outcomeKey(form.last).tone}`}>
                    {t(outcomeKey(form.last).key, { when: momentText(form.last.ts, now, t, locale) })}
                    {form.last.outcome === "error" && form.last.message ? ` — ${form.last.message}` : ""}</span>
                    : <span className="muted">{t("sched.never")}</span>}
                </div>
                {(form.skips ?? 0) >= 3 && <p className="small warn-text">{t("sched.keepsSkipping", { n: form.skips ?? 0 })}</p>}
                {form.mode === "system" && form.system && (
                  <div className="conn-status-row">
                    <span className="conn-status-label">{t("sched.taskLabel")}</span>
                    <span className={`conn-test-line ${form.system === "registered" ? "ok" : form.system === "paused" ? "" : "bad"}`}
                      title={form.system_task}>{t(`sched.task.${form.system}` as never)}
                      {form.system === "registered" && form.system_task ? <> · <code className="sched-task-name">{form.system_task}</code></> : null}</span>
                    {["missing", "changed"].includes(form.system) && !dirty && (
                      <button className="small" disabled={busy} onClick={() => void registerTask()}>{t("sched.taskRegister")}</button>)}
                  </div>)}
                {form.notice_action && form.notice_sent && !form.notice_sent.ok && (
                  <p className="small warn-text">{t("sched.noticeFailed", { error: form.notice_sent.error ?? "" })}</p>)}
                <div className="conn-status-row">
                  {!(form.missed_times && form.enabled) && (  // with missed times, "Run once now" above does it
                    <button className={`small btn-run${envKind === "prod" ? " prod" : ""}`} disabled={busy || dirty || !form.enabled}
                      title={dirty ? t("sched.saveFirst") : undefined} onClick={runNow}>
                      ▶ {t(envKind === "prod" ? "sched.runNowProd" : "sched.runNow")}</button>)}
                  <button className="small" disabled={busy || dirty} onClick={togglePause}>
                    {t(form.enabled ? "sched.pause" : "sched.resume")}</button>
                  {dirty && <span className="muted small">{t("sched.saveFirst")}</span>}
                </div>
              </div>)}

            <fieldset className="sched-sec">
              <legend>{t("sched.when")}</legend>
              <div className="seg" role="radiogroup" aria-label={t("sched.when")}>
                {(["daily", "weekly", "every", "cron"] as const).map((k) => (
                  <button key={k} role="radio" aria-checked={form.when.kind === k} className={`small${form.when.kind === k ? " on" : ""}`}
                    onClick={() => setWhen({ kind: k })}>{t(`sched.kind.${k}`)}</button>))}
              </div>
              {form.when.kind === "weekly" && (
                <div className="sched-days" role="group" aria-label={t("sched.days")}>
                  {DAYS.map((d) => {
                    const on = form.when.days.includes(d);
                    return <button key={d} className={`small sched-day${on ? " on" : ""}`} aria-pressed={on} title={dayName(d, locale, "long")}
                      onClick={() => setWhen({ days: on ? form.when.days.filter((x) => x !== d) : [...form.when.days, d] })}>{dayName(d, locale)}</button>;
                  })}
                </div>)}
              {form.when.kind === "cron" ? <CronField value={form.when.cron ?? ""} invalid={whenProblems.length > 0}
                errors={whenProblems.map((p) => fieldText(localizeServer(p, p.msg, lang)))} onChange={(cron) => setWhen({ cron })} />
                : form.when.kind === "every"
                ? <div className="row sched-every">
                  <label className="row small">{t("sched.every")}
                    <input type="number" min={1} max={10000} value={form.when.every} aria-label={t("sched.everyN")}
                      aria-invalid={whenProblems.length > 0 || undefined} aria-describedby={whenProblems.length ? "sched-when-err" : undefined}
                      onChange={(e) => setWhen({ every: Math.max(1, Number(e.target.value) || 1) })} /></label>
                  <select value={form.when.unit} aria-label={t("sched.unit")} onChange={(e) => setWhen({ unit: e.target.value as When["unit"] })}>
                    <option value="minutes">{t("sched.minutes")}</option><option value="hours">{t("sched.hours")}</option>
                  </select></div>
                : <label className="row small sched-time">{t("sched.at")}
                  <input type="time" value={form.when.time} aria-invalid={whenProblems.length > 0 || undefined}
                    aria-describedby={whenProblems.length ? "sched-when-err" : undefined} onChange={(e) => setWhen({ time: e.target.value })} /></label>}
              {form.when.kind !== "cron" && whenProblems.map((p, i) => <p key={i} id={i === 0 ? "sched-when-err" : undefined} className="field-err small" role="alert">
                {fieldText(localizeServer(p, p.msg, lang))}</p>)}
              {whenProblems.length === 0 && <p className="field-hint">{whenText(form.when, t, locale)}
                {form.when.kind === "cron" ? <> · <code>cron {form.when.cron}</code></> : null} · {t("sched.tz")}</p>}
              {preview.length > 0 && (
                <details className="sched-preview"><summary className="small">{t("sched.nextFive")}{dirty ? ` ${t("sched.untilSaved")}` : ""}</summary>
                  <ul className="small">{preview.map((x) => <li key={x}>{momentText(x, now, t, locale)}</li>)}</ul></details>)}
            </fieldset>

            {form.flow && (
              <fieldset className="sched-sec">
                <legend>{t("sched.inputs")}</legend>
                <p className="lib-note small">{t("sched.noAgentHint")}</p>
                {inputsOf.length === 0 && <p className="muted small">{t("sched.noInputs")}</p>}
                {inputsOf.map(([n, x]) => {
                  const src = form.inputs[n];
                  const kind = sourceKind(src);
                  const fromRun = kind === "run";
                  const setSrc = (v: Schedule["inputs"][string] | null) => set({ inputs: Object.fromEntries(
                    Object.entries({ ...form.inputs, [n]: v }).filter(([, y]) => y != null)) as Schedule["inputs"] });
                  const toggle = (
                    <span className="seg sched-src" role="radiogroup" aria-label={t("sched.sourceOf", { name: x.label || n })}>
                      <button role="radio" aria-checked={kind === "value"} className={`small${kind === "value" ? " on" : ""}`} disabled={x.type === "file"}
                        onClick={() => setSrc(null)}>{t("sched.src.value")}</button>
                      <button role="radio" aria-checked={fromRun} className={`small${fromRun ? " on" : ""}`}
                        onClick={() => setSrc({ flow: form.flow, output: "" })}>{t("sched.src.run")}</button>
                      <button role="radio" aria-checked={kind === "action"} className={`small${kind === "action" ? " on" : ""}`} disabled={x.type === "file"}
                        onClick={() => setSrc({ connector: "", action: "", params: {}, field: "" })}>{t("sched.src.action")}</button>
                    </span>);
                  const required = x.required !== false && x.default === undefined;
                  const head = <div className="field-label-row sched-input-head"><span className="field-label">{x.label || n}{required ? " *" : ""}</span>
                    <span className="port-tag">{typeTag(x.type ?? "text", x.multiple)}</span><span className="grow" />{toggle}</div>;
                  return (
                    <div key={n} className="sched-input">
                      {kind === "action" ? <>{head}<ConnectorRead value={src!} onChange={(v) => setSrc(v)} /></>
                        : fromRun ? <>{head}<FromRun flows={flows.filter((f) => f.valid)} value={src!} want={x.type ?? "text"} onChange={(v) => setSrc(v)} /></>
                        : x.type === "file" ? <>{head}<p className={`small ${x.required === false ? "muted" : "warn-text"}`}>{t(x.required === false ? "sched.fileOptional" : "sched.fileInput", { name: x.label || n })}</p></>
                        : <ValueField name={n} t={x} value={values[n] ?? formValue(x, x.default)} labelAction={toggle}
                          onChange={(v) => setValues((p) => ({ ...p, [n]: v }))} />}
                    </div>);
                })}
                <Problems items={problems.filter((p) => partOf(p) === "inputs")} lang={lang} />
              </fieldset>)}

            <fieldset className="sched-sec">
              <legend>{t("sched.how")}</legend>
              <label className="field"><span className="field-label">{t("sched.title2")}</span>
                <input value={form.title} maxLength={80} placeholder={form.flow ? flowTitle(form.flow) : ""}
                  onChange={(e) => set({ title: e.target.value })} /></label>
              {envs.length > 0 && (
                <label className="field"><span className="field-label">{t("sched.env")}</span>
                  <select value={form.env ?? ""} onChange={(e) => set({ env: e.target.value || null })}>
                    {envs.map((e) => <option key={e.name} value={e.name}>{e.name} ({e.kind})</option>)}
                  </select>
                  {envKind === "prod" && <span className="field-hint warn-text">{t("sched.prodNote")}</span>}</label>)}
              <label className="field"><span className="field-label">{t("sched.notice")}</span>
                <select value={form.notice} onChange={(e) => set({ notice: e.target.value as Schedule["notice"] })}>
                  {(["problems", "always", "never"] as const).map((k) => <option key={k} value={k}>{t(`sched.notice.${k}`)}</option>)}
                </select>
                <span className="field-hint">{t("sched.noticeHint")}</span></label>
              <label className="check sched-desktop">
                <input type="checkbox" checked={!!form.desktop && form.notice !== "never"} disabled={form.notice === "never"}
                  onChange={(e) => set({ desktop: e.target.checked || undefined })} />
                {t("sched.desktop")}
              </label>
              <span className="field-hint">{t("sched.desktopHint")}{" "}
                <button className="link small" disabled={form.notice === "never"} onClick={async () => {
                  const r = await ra.call<{ ok: boolean }>("/api/notify-test", "POST", { text: t("sched.desktopTestText") }).catch(() => ({ ok: false }));
                  setMsg(r.ok ? { text: t("sched.desktopTestSent") } : { text: t("sched.desktopTestFailed"), bad: true });
                }}>{t("sched.desktopTest")}</button></span>
              <div className="field" role="radiogroup" aria-label={t("sched.where")}>
                <span className="field-label">{t("sched.where")}</span>
                <label className="check"><input type="radio" name="sched-where" checked={form.mode !== "system"}
                  onChange={() => set({ mode: "studio" })} />{t("sched.whereStudioOpt")}</label>
                <label className="check"><input type="radio" name="sched-where" checked={form.mode === "system"}
                  onChange={() => set({ mode: "system" })} />{t("sched.whereSystemOpt")}</label>
                {form.mode === "system"
                  ? <ul className="sched-note warn small">
                    <li>{t("sched.closed1")}</li><li>{t("sched.closed2")}</li><li>{t("sched.closed3")}</li>
                    {envKind === "prod" && <li>{t("sched.closedProd")}</li>}</ul>
                  : <span className="field-hint">{t("sched.whereStudio")}</span>}
                <span className="field-hint">{t("sched.missedRule")}</span>
              </div>
              <NoticeField value={form.notice_action ?? null} approved={!noticeChanged && !!form.notice_action}
                example={exampleValues(form.title || flowTitle(form.flow), form.flow)}
                onChange={(n) => set({ notice_action: n })} />
            </fieldset>

          </div>
        ) : (
          <div className="conns-form muted"><p>{t("sched.empty")}</p>
            {msg && <p className={`msg${msg.bad ? " bad" : ""}`}>{msg.text}</p>}</div>
        )}
      </div>
    </Modal>
  );
  void tOr;
}

/** Where a problem shows: the part of the form it is about. */
function partOf(p: Problem): "when" | "inputs" | "flow" {
  const c = p.code ?? "";
  if (/^schedule\.(time_invalid|days_empty|every_too_small|cron_)/.test(c) || /^when/.test(p.msg)) return "when";
  if (/^schedule\.(input_|secret_value|connector_|action_)/.test(c) || /^inputs/.test(p.msg)) return "inputs";
  return "flow";
}

/** A problem under its own field: without the field's name in front ("every: …"). */
const fieldText = (s: string) => { const x = s.replace(/^[a-z ]+:\s*/i, ""); return x.charAt(0).toUpperCase() + x.slice(1); };

function Problems({ items, lang, extra }: { items: Problem[]; lang: string; extra?: ReactNode }) {
  if (!items.length) return null;
  const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
  return (
    <div className="sched-problems" role="alert">
      {items.map((p, i) => <p key={i} className="msg bad">{cap(localizeServer(p, p.msg, lang))}
        {i === items.length - 1 && extra ? <> {extra}</> : null}</p>)}
    </div>);
}

/** An input from the last finished run of a flow: the flow, then one of its outputs (with its
 * type; a type that cannot feed the input is said). */
function FromRun({ flows, value, want, onChange }: {
  flows: FlowSummary[]; value: { flow?: string; output?: string }; want: string;
  onChange: (v: { flow: string; output: string }) => void;
}) {
  const { t } = useI18n();
  const [outs, setOuts] = useState<{ ref: string; type: string }[]>([]);
  useEffect(() => {
    if (!value.flow) return;
    let live = true;
    api.load(value.flow).then((d) => {
      if (!live) return;
      const o = Object.entries(d.spec.agents ?? {}).flatMap(([a, x]) =>
        Object.entries(x.outputs ?? {}).filter(([, y]) => y.type !== "file").map(([n, y]) => ({ ref: `${a}.${n}`, type: y.type ?? "text" })));
      setOuts(o);
      if (!value.output && o[0]) onChange({ flow: value.flow!, output: (o.find((x) => fits(x.type, want)) ?? o[0]).ref });
    }).catch(() => live && setOuts([]));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value.flow]);
  const picked = outs.find((o) => o.ref === value.output);
  return (
    <div className="grid2 sched-fromrun">
      <label className="field"><span className="field-label">{t("sched.flow")}</span>
        <select value={value.flow ?? ""} onChange={(e) => onChange({ flow: e.target.value, output: "" })}>
          {flows.map((f) => <option key={f.name} value={f.name}>{f.title || f.name}</option>)}
        </select></label>
      <label className="field"><span className="field-label">{t("sched.fromOutput")}</span>
        <select value={value.output ?? ""} onChange={(e) => onChange({ flow: value.flow ?? "", output: e.target.value })}>
          {outs.length === 0 && <option value="">{t("sched.noOutputs")}</option>}
          {outs.map((o) => <option key={o.ref} value={o.ref}>{o.ref} · {o.type}</option>)}
        </select>
        {picked && !fits(picked.type, want)
          ? <span className="field-err small">{t("sched.typeMismatch", { from: picked.type, to: want })}</span>
          : <span className="field-hint">{t("sched.fromHint")}</span>}</label>
    </div>
  );
}

/** Whether a value of type `from` can feed an input of type `to` (the server checks it too). */
function fits(from: string, to: string): boolean {
  return from === to || ["text", "markdown", "json"].includes(to) || (from === "integer" && to === "number");
}

const CRON_EXAMPLES = ["0 9 * * 1-5", "*/30 8-18 * * *", "0 7 1 * *", "0 18 * * fri"];

/** A cron expression (5 fields): its problem right under it, then the meaning of each field and
 * a few examples to take (said in words the same way as the summary). */
function CronField({ value, invalid, errors, onChange }: { value: string; invalid: boolean; errors: string[]; onChange: (v: string) => void }) {
  const { t, lang } = useI18n();
  const locale = lang === "pt" ? "pt-PT" : lang;
  return (
    <div className="sched-cron">
      <label className="field"><span className="field-label">{t("sched.cronLabel")}</span>
        <input className="mono" value={value} spellCheck={false} placeholder="0 9 * * 1-5" onChange={(e) => onChange(e.target.value)}
          aria-invalid={invalid || undefined} aria-describedby={invalid ? "sched-when-err" : "sched-cron-help"} /></label>
      {errors.map((e, i) => <p key={i} id={i === 0 ? "sched-when-err" : undefined} className="field-err small" role="alert">{e}</p>)}
      <span className="field-hint" id="sched-cron-help">{t("sched.cronHelp")}</span>
      <div className="sched-cron-ex">
        {CRON_EXAMPLES.map((x) => (
          <button key={x} className="small" onClick={() => onChange(x)} title={x}><code>{x}</code> {describeCron(x, t, locale)}</button>))}
      </div>
    </div>
  );
}

type ConnMeta = Record<string, { type?: string; actions?: Record<string, { description?: string; access?: string;
  params?: Record<string, { required?: boolean; type?: string; options?: string[]; description?: string }> }> }>;
let connsOnce: Promise<ConnMeta> | null = null;
let connCache: ConnMeta | null = null;  // the last list (where a message goes)
const loadConns = () => (connsOnce ??= fetch("/api/connections").then((r) => r.json())
  .then((d: { connections?: ConnMeta }) => (connCache = d.connections ?? {})).catch(() => ({})));

/** An input read just before the run with a connector's read action: the connector, the action,
 * its fixed parameters, the field of the result to take, optionally only a part of it; "Test
 * now" runs it once and shows the value (nothing saved). */
function ConnectorRead({ value, onChange }: { value: InputSource; onChange: (v: InputSource) => void }) {
  const { t, lang } = useI18n();
  const [conns, setConns] = useState<ConnMeta | null>(null);
  const [test, setTest] = useState<{ ok: boolean; text: string; paths?: string[] } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { connsOnce = null; void loadConns().then(setConns); }, []);
  const readable = Object.entries(conns ?? {}).map(([n, c]) => [n, Object.entries(c.actions ?? {})
    .filter(([, a]) => (a.access ?? "read") === "read")] as const).filter(([, acts]) => acts.length > 0);
  const acts = readable.find(([n]) => n === value.connector)?.[1] ?? [];
  const action = acts.find(([n]) => n === value.action)?.[1];
  const set = (p: Partial<InputSource>) => { setTest(null); onChange({ ...value, ...p }); };
  useEffect(() => {  // the first connector and action that can read, when none is chosen yet
    if (!conns || value.connector) return;
    const [c, a] = readable[0] ?? [];
    if (c && a) onChange({ ...value, connector: c, action: a[0][0], params: {} });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conns]);
  const tryIt = async () => {
    setBusy(true); setTest(null);
    try {
      const r = await ra.call<{ ok: boolean; value?: string; type?: string; reason?: string; error?: string; paths?: string[]; text?: string }>(
        "/api/schedules/test-read", "POST", { ...value, params: value.params ?? {}, match: value.match || undefined });
      const act = `${value.connector} · ${value.action}`;
      setTest(r.ok ? { ok: true, text: t("sched.readGot", { value: r.value ?? "", type: r.type ?? "text" }) }
        : r.reason === "no_value" ? { ok: false, text: t("sched.readNoValue", { field: value.field ?? "", action: act }),
          paths: r.paths }
        : r.reason === "no_match" ? { ok: false, text: t("sched.readNoMatch", { text: r.text ?? "" }) }
        : { ok: false, text: t("sched.readFailed", { action: act, error: r.error ?? "" }) });
    } catch (e) {
      const d = e instanceof ApiError ? (e.detail as { problems?: Problem[] } | undefined) : undefined;
      setTest({ ok: false, text: d?.problems ? d.problems.map((p) => localizeServer(p, p.msg, lang)).join("; ") : String(e) });
    } finally { setBusy(false); }
  };
  const missing = [...Object.entries(action?.params ?? {}).filter(([p, d]) => d.required !== false && !value.params?.[p]).map(([p]) => p),
    ...(value.field ? [] : [t("sched.readField").toLowerCase()])];
  const lacking = !value.connector || !value.action ? t("sched.readPick") : missing.length ? t("sched.readFillFirst", { names: missing.join(", ") }) : null;
  if (conns && readable.length === 0) return <p className="small warn-text">{t("sched.noReadConnectors")}</p>;
  return (
    <div className="sched-read">
      <div className="grid2">
        <label className="field"><span className="field-label">{t("sched.readConnector")}</span>
          <select value={value.connector ?? ""} onChange={(e) => {
            const a = readable.find(([n]) => n === e.target.value)?.[1][0]?.[0] ?? "";
            set({ connector: e.target.value, action: a, params: {} });
          }}>
            {readable.map(([n]) => <option key={n} value={n}>{n}</option>)}
          </select></label>
        <label className="field"><span className="field-label">{t("sched.readAction")}</span>
          <select value={value.action ?? ""} onChange={(e) => set({ action: e.target.value, params: {} })}>
            {acts.map(([n, a]) => <option key={n} value={n} title={a.description}>{n}</option>)}
          </select>
          {action?.description && <span className="field-hint">{action.description}</span>}</label>
      </div>
      {Object.entries(action?.params ?? {}).map(([p, d]) => (
        <label key={p} className="field"><span className="field-label">{p}{d.required !== false ? " *" : ""}</span>
          {d.options?.length
            ? <select value={value.params?.[p] ?? ""} onChange={(e) => set({ params: { ...value.params, [p]: e.target.value } })}>
              <option value="" />{d.options.map((o) => <option key={o} value={o}>{o}</option>)}</select>
            : <input value={value.params?.[p] ?? ""} onChange={(e) => set({ params: { ...value.params, [p]: e.target.value } })} />}
          {d.description && <span className="field-hint">{d.description}</span>}</label>))}
      <label className="field"><span className="field-label">{t("sched.readField")} *</span>
        <input className="mono" value={value.field ?? ""} placeholder="items[].price" onChange={(e) => set({ field: e.target.value })} />
        <span className="field-hint">{t("sched.readFieldHint")}</span></label>
      <details className="sched-read-more" open={!!value.match}>
        <summary className="small">{t("sched.readMatch")}</summary>
        <input className="mono" value={value.match ?? ""} placeholder="([0-9.]+)" aria-label={t("sched.readMatch")}
          onChange={(e) => set({ match: e.target.value })} />
        <span className="field-hint">{t("sched.readMatchHint")}</span>
      </details>
      <div className="row">
        <button className="small" disabled={busy || !!lacking} title={lacking ?? undefined} onClick={tryIt}>{t("sched.readTest")}</button>
        {lacking && !test && <span className="muted small">{lacking}</span>}
        {test && <span className={`small ${test.ok ? "ok-text" : "field-err"}`} role="status">{test.text}</span>}
      </div>
      {!!test?.paths?.length && <div className="field-hint sched-paths">{t("sched.readPaths")}{" "}
        {test.paths.map((p) => <button key={p} className="link small mono" title={t("sched.readUsePath")} onClick={() => set({ field: p })}>{p}</button>)}</div>}
      <span className="field-hint">{t("sched.readNote")}</span>
    </div>
  );
}

const NOTICE_PARTS = ["title", "status", "run", "when", "link", "flow"];

/** A message sent with a connector when a run ends: the connector, its action, the texts of its
 * parameters (with {title} {status} {run} {when} {link} {flow}) and when. Saving asks the person
 * to approve exactly that; any later change needs a new approval. */
function NoticeField({ value, approved, onChange, example }: { value: NoticeAction | null; approved: boolean;
  onChange: (n: NoticeAction | null) => void; example: Record<string, string> }) {
  const { t } = useI18n();
  const [conns, setConns] = useState<ConnMeta | null>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const boxes = useRef<Record<string, HTMLTextAreaElement | null>>({});
  /** A part goes where the cursor is, with a space before it when it would touch a word. */
  const insertAt = (p: string, part: string) => {
    if (!value) return;
    const text = value.params[p] ?? "";
    const el = boxes.current[p];
    const at = el ? el.selectionStart : text.length;
    const end = el ? el.selectionEnd : text.length;
    const before = text.slice(0, at);
    const glue = before && !/\s$/.test(before) ? " " : "";
    set({ params: { ...value.params, [p]: before + glue + part + text.slice(end) } });
    setTimeout(() => { if (el) { el.focus(); const c = at + glue.length + part.length; el.setSelectionRange(c, c); } }, 0);
  };
  useEffect(() => { connsOnce = null; void loadConns().then(setConns); }, []);
  const withActions = Object.entries(conns ?? {}).filter(([, c]) => Object.keys(c.actions ?? {}).length > 0);
  const acts = Object.entries(conns?.[value?.connector ?? ""]?.actions ?? {});
  const action = acts.find(([n]) => n === value?.action)?.[1];
  const set = (p: Partial<NoticeAction>) => value && onChange({ ...value, ...p });
  const start = () => {
    const [c, meta] = withActions[0] ?? [];
    const a = Object.keys(meta?.actions ?? {})[0];
    if (c && a) onChange({ connector: c, action: a, params: {}, on: "problems" });
  };
  return (
    <div className="field sched-notice">
      <label className="check"><input type="checkbox" checked={!!value} disabled={!value && withActions.length === 0}
        onChange={(e) => (e.target.checked ? start() : onChange(null))} />{t("sched.noticeAction")}</label>
      {!value && withActions.length === 0 && conns && <span className="field-hint">{t("sched.noticeNoConnectors")}</span>}
      {value && <>
        <div className="grid2">
          <label className="field"><span className="field-label">{t("sched.readConnector")}</span>
            <select value={value.connector} onChange={(e) => onChange({ ...value, connector: e.target.value,
              action: Object.keys(conns?.[e.target.value]?.actions ?? {})[0] ?? "", params: {} })}>
              {withActions.map(([n]) => <option key={n} value={n}>{n}</option>)}
            </select></label>
          <label className="field"><span className="field-label">{t("sched.noticeActionLabel")}</span>
            <select value={value.action} onChange={(e) => set({ action: e.target.value, params: {} })}>
              {acts.map(([n, a]) => <option key={n} value={n}>{n}{a.access === "write" ? ` (${t("sched.noticeWrites")})` : ""}</option>)}
            </select>
            {action?.description && <span className="field-hint">{action.description}</span>}</label>
        </div>
        {destination(value) && <span className="field-hint">{t("sched.noticeTo", { to: destination(value) })}</span>}
        {Object.entries(action?.params ?? {}).map(([p, d]) => (
          <label key={p} className="field"><span className="field-label">{p}{d.required !== false ? " *" : ""}</span>
            <textarea rows={2} value={value.params[p] ?? ""} onFocus={() => setFocus(p)}
              ref={(el) => { boxes.current[p] = el; }}
              onChange={(e) => set({ params: { ...value.params, [p]: e.target.value } })} />
            {value.params[p] && <span className="sched-preview-line">{t("sched.noticeExample")} {renderNotice(value.params[p], example)}</span>}
          </label>))}
        <div className="sched-parts small">{t("sched.noticeParts")}{" "}
          {NOTICE_PARTS.map((x) => <button key={x} className="link small mono" disabled={!focus}
            aria-label={t("sched.insertPart", { part: `{${x}}`, what: t(`sched.part.${x}` as never) })}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => focus && insertAt(focus, `{${x}}`)}>{`{${x}}`}</button>)}</div>
        <label className="field"><span className="field-label">{t("sched.noticeOn")}</span>
          <select value={value.on} onChange={(e) => set({ on: e.target.value as NoticeAction["on"] })}>
            <option value="problems">{t("sched.noticeOnProblems")}</option><option value="always">{t("sched.noticeOnAlways")}</option>
          </select></label>
        <span className={`small ${approved ? "ok-text" : "warn-text"}`}>{t(approved ? "sched.noticeApproved" : "sched.noticeToApprove")}</span>
      </>}
    </div>
  );
}

/** Example values for a message: this schedule's names, a run that did not end well, now. */
function exampleValues(title = "My schedule", flow = "my-flow"): Record<string, string> {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  const stamp = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`;
  return { flow, title, status: "error", run: `${flow}-s1a2b-${stamp}`,
    when: `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}`,
    link: `${location.origin}/#flow=${flow}&run=${flow}-s1a2b-${stamp}` };
}

/** A new schedule's id (4 characters, like the server's): chosen before the review. */
function freshId(taken: Set<string>): string {
  for (;;) {
    const id = Math.random().toString(16).slice(2, 6);
    if (id.length === 4 && !/^\d+$/.test(id) && !taken.has(id)) return id;
  }
}

/** What the person allows before saving: the Windows task and the message, in labelled rows. */
function Review({ task, message, example }: { task: { flow: string; rule: string; name: string; folder: string } | null;
  message: NoticeAction | null; example: Record<string, string> }) {
  const { t } = useI18n();
  return (
    <div className="review">
      {task && <section>
        <h3>{t("sched.reviewTask")}</h3>
        <dl className="review-dl">
          <dt>{t("sched.flow")}</dt><dd>{task.flow}</dd>
          <dt>{t("sched.reviewRule")}</dt><dd>{task.rule}</dd>
          <dt>{t("sched.reviewRunsAs")}</dt><dd>{t("sched.reviewRunsAsText")}</dd>
          <dt>{t("sched.reviewTaskName")}</dt><dd className="mono">{task.name}</dd>
          <dt>{t("sched.reviewFolder")}</dt><dd className="mono">{task.folder}</dd>
        </dl>
        <p className="review-note">{t("sched.reviewEnv")}</p>
        <p className="review-note muted">{t("sched.reviewRemove")}</p>
      </section>}
      {message && <section>
        <h3>{t("sched.reviewMessage")}</h3>
        <dl className="review-dl">
          <dt>{t("sched.noticeActionLabel")}</dt><dd>{message.connector} · {message.action}
            {destination(message) && <><br /><code>{destination(message)}</code></>}</dd>
          {Object.entries(message.params).map(([k, v]) => <Fragment key={k}>
            <dt>{k.charAt(0).toUpperCase() + k.slice(1)}</dt><dd><pre className="review-block">{v}</pre></dd>
            <dt>{t("sched.reviewExample")}</dt><dd><pre className="review-block">{renderNotice(v, example)}</pre></dd>
          </Fragment>)}
          <dt>{t("sched.noticeOn")}</dt><dd>{t(message.on === "always" ? "sched.noticeOnAlways" : "sched.noticeOnProblems")}</dd>
        </dl>
        {Object.values(message.params).some((v) => v.includes("{link}")) && <p className="review-note">{t("sched.linkLocal")}</p>}
        <p className="review-note muted">{t("sched.reviewNoAsk")}</p>
      </section>}
    </div>
  );
}

/** The text with its {parts} filled in (the same names the studio fills when it sends). */
export function renderNotice(text: string, v: Record<string, string>): string {
  return text.replace(/\{(flow|title|status|run|when|link)\}/g, (_, k: string) => v[k] ?? "");
}

/** Where a message goes: the connector's address and the action's method and path. */
function destination(n: NoticeAction): string {
  const c = (connCache ?? {})[n.connector] as { base_url?: string; actions?: Record<string, { method?: string; path?: string }> } | undefined;
  const a = c?.actions?.[n.action];
  return a?.path ? `${a.method ?? "GET"} ${(c?.base_url ?? "").replace(/\/$/, "")}${a.path}` : "";
}
