/** The Schedules window: the schedules of this workspace (list) and one schedule (detail): when it
 * runs, where its inputs come from, its environment and what to tell you. A schedule runs while
 * the studio is open; a time that passes while it is closed waits for you (Run now / Skip). */
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import { useDialog } from "./Dialog";
import { useI18n } from "./i18n";
import { localizeServer, type ServerMsg } from "./i18n/server";
import { Modal } from "./Modal";
import { formValue, sendValue, ValueField, type FormVal } from "./RunForm";
import { MoreMenu } from "./RunParts";
import { ApiError, runApi } from "./runActions";
import { blankWhen, DAYS, dayName, momentText, outcomeKey, saveBody, stable, whenText, type Schedule, type When } from "./schedText";
import type { FlowRaw, FlowSummary } from "./types";
import { shortPath } from "./Workspaces";
import { typeTag } from "./nodes";

type Env = { name: string; kind: string };
type ListData = { schedules: Schedule[]; file: string; environments: Env[]; default_env: string | null;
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
  const first = useRef(true);  // the first load picks a schedule, unless you picked one already

  const reload = useCallback(async (pick?: string | null) => {
    const d = await fetch(`/api/schedules`).then((r) => r.json()) as ListData;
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
    })().catch((e) => setMsg({ text: String(e), bad: true }));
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
      if (x.type === "file") continue;
      const v = sendValue(x, values[n] ?? formValue(x, x.default));
      // the flow's own default needs no value here (the run takes it): not a change either
      const isDefault = x.default != null && JSON.stringify(v.value) === JSON.stringify(x.default);
      if (v.value !== undefined && !(isDefault && !src)) inputs[n] = { value: v.value };
    }
    return { ...saveBody(form), inputs };
  }, [form, values, spec]);
  const dirty = !!body && stable(body) !== saved;
  const isNew = !!form && !sel;

  const set = (p: Partial<Schedule>) => setForm((f) => (f ? { ...f, ...p } : f));
  const setWhen = (p: Partial<When>) => setForm((f) => (f ? { ...f, when: { ...f.when, ...p } } : f));

  const save = async () => {
    if (!body || !form) return;
    setBusy(true); setProblems([]); setMsg(null);
    try {
      const s = await ra.call<Schedule>(`/api/schedules/${enc(sel ?? "new")}`, "PUT", body);
      await reload();
      show(s);
      changed();
      setMsg({ text: t("sched.saved") });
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
  const togglePause = async () => {
    if (!form || !sel) return;
    const s = await ra.call<Schedule>(`/api/schedules/${enc(sel)}`, "PUT", { ...saveBody(data!.schedules.find((x) => x.id === sel)!), enabled: !form.enabled });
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
              <span className="tag">{t("sched.inStudio")}</span>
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
                {(["daily", "weekly", "every"] as const).map((k) => (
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
              {form.when.kind === "every"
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
              {whenProblems.map((p, i) => <p key={i} id={i === 0 ? "sched-when-err" : undefined} className="field-err small" role="alert">
                {fieldText(localizeServer(p, p.msg, lang))}</p>)}
              {whenProblems.length === 0 && <p className="field-hint">{whenText(form.when, t, locale)} · {t("sched.tz")}</p>}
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
                  const fromRun = src?.flow != null;
                  const setSrc = (v: Schedule["inputs"][string] | null) => set({ inputs: Object.fromEntries(
                    Object.entries({ ...form.inputs, [n]: v }).filter(([, y]) => y != null)) as Schedule["inputs"] });
                  const toggle = (
                    <span className="seg sched-src" role="radiogroup" aria-label={t("sched.sourceOf", { name: x.label || n })}>
                      <button role="radio" aria-checked={!fromRun} className={`small${!fromRun ? " on" : ""}`} disabled={x.type === "file"}
                        onClick={() => setSrc(null)}>{t("sched.src.value")}</button>
                      <button role="radio" aria-checked={fromRun} className={`small${fromRun ? " on" : ""}`}
                        onClick={() => setSrc({ flow: form.flow, output: "" })}>{t("sched.src.run")}</button>
                    </span>);
                  const required = x.required !== false && x.default === undefined;
                  const head = <div className="field-label-row sched-input-head"><span className="field-label">{x.label || n}{required ? " *" : ""}</span>
                    <span className="port-tag">{typeTag(x.type ?? "text", x.multiple)}</span><span className="grow" />{toggle}</div>;
                  return (
                    <div key={n} className="sched-input">
                      {fromRun ? <>{head}<FromRun flows={flows.filter((f) => f.valid)} value={src!} want={x.type ?? "text"} onChange={(v) => setSrc(v)} /></>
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
              <p className="field-hint">{t("sched.whereStudio")} {t("sched.missedRule")}</p>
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
  if (/^schedule\.(time_invalid|days_empty|every_too_small)$/.test(c) || /^when/.test(p.msg)) return "when";
  if (/^schedule\.(input_|secret_value)/.test(c) || /^inputs/.test(p.msg)) return "inputs";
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
