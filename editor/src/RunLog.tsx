// The log of a run: one line per event (time since the start, the step it belongs to, the text),
// with filters by kind and by step, search, copy and download, in time order or grouped by step.
// Tool calls show their outcome on their own line; the links a step follows share one line.
import { useEffect, useId, useMemo, useRef, useState, type CSSProperties } from "react";
import { useI18n } from "./i18n";
import { foldLinks, line, logOffset, outcomeText, retriedFailures, timeWidth, type LogKind } from "./runLines";
import { download, fullTime, MoreMenu, useCopy } from "./RunParts";
import { nodeOf, toolOutcome, type Ev } from "./runSteps";

export { line, outcomeText, type LogKind } from "./runLines";

const stored = (k: string, d: boolean) => { try { const v = localStorage.getItem(k); return v === null ? d : v === "1"; } catch { return d; } };
const keep = (k: string, v: boolean) => { try { localStorage.setItem(k, v ? "1" : "0"); } catch { /* no storage */ } };

export function LogView({ events, t0, steps, fileName, onStep, only }: {
  events: Ev[]; t0?: number; steps: string[]; fileName: string; onStep: (node: string) => void;
  /** A step to filter to, from "Open in Log" on a step (its nonce changes each time). */
  only?: { node: string; nonce: number } | null;
}) {
  const i18n = useI18n();
  const { t, lang } = i18n;
  const [filter, setFilter] = useState<LogKind>("all");
  const [step, setStep] = useState(only?.node ?? "");
  useEffect(() => { if (only) setStep(only.node); }, [only]);
  const [query, setQuery] = useState("");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const panelId = useId();
  useEffect(() => {  // Escape closes the filters' panel (also from one of its lists)
    if (!filtersOpen) return;
    const key = (e: globalThis.KeyboardEvent) => { if (e.key === "Escape") setFiltersOpen(false); };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [filtersOpen]);
  const [clockTime, setClockTime] = useState(false);
  const [byStep, setByStep] = useState(() => stored("afs.log.byStep", false));
  const [showText, setShowText] = useState(() => stored("afs.log.text", true));  // the agents' own words
  const [opened, setOpened] = useState<Set<number>>(new Set());  // text lines shown whole
  const [copied, copy] = useCopy();
  const list = useRef<HTMLOListElement>(null);
  const nextErr = useRef(0);
  const outcome = useMemo(() => toolOutcome(events), [events]);
  const retried = useMemo(() => retriedFailures(events), [events]);
  const lines = useMemo(() => foldLinks(events.map((e) => {
    const raw = line(e, i18n);
    // a failure that ran again by itself is a warning, not an error
    const l = raw && retried.has(e.i) ? { ...raw, kind: "flow" as LogKind, cls: e.type === "result" ? "info" : "gate",
      text: raw.text.replace(/^✗/, "↻") } : raw;
    // a tool call that failed counts as an error (its error is on its tool's line)
    const bad = l && e.type === "tool" && typeof e.id === "string" && outcome[e.id]?.type === "tool_error";
    return { e, l: bad ? { ...l, kind: "errors" as LogKind } : l, node: nodeOf(e) };
  }).filter((x): x is { e: Ev; l: NonNullable<ReturnType<typeof line>>; node: string | undefined } => !!x.l)), [events, i18n, outcome, retried]);
  const filtered = lines.filter(({ l, node }) => (filter === "all" || l.kind === filter) && (!step || node === step)
    && (showText || l.kind !== "text" || filter === "text")
    && (!query.trim() || `${node ?? ""} ${l.text}`.toLowerCase().includes(query.trim().toLowerCase())));
  // grouped by step: the run's own lines first, then each step in the flow's order (time order inside)
  const shown = byStep ? [...filtered].sort((a, b) => (a.node ? steps.indexOf(a.node) + 1 : 0) - (b.node ? steps.indexOf(b.node) + 1 : 0)) : filtered;
  const count = (k: LogKind) => lines.filter((x) => x.l.kind === k).length;
  const errors = count("errors");
  const when = (ts?: number) => !ts ? "" : clockTime
    ? new Date(ts * 1000).toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit", second: "2-digit" })
    : t0 ? `+${logOffset(ts - t0)}` : "";
  const asText = () => lines.map(({ e, l, node }) => `${when(e.ts)}\t${node ?? "-"}\t${l.text}`).join("\n");
  const toNextError = () => {
    const els = list.current?.querySelectorAll<HTMLElement>("li.err") ?? [];
    if (!els.length) return;
    const el = els[nextErr.current % els.length];
    nextErr.current += 1;
    el.scrollIntoView({ block: "center", behavior: "smooth" });
    el.classList.add("flash");
    setTimeout(() => el.classList.remove("flash"), 1200);
  };
  const clearFilters = () => { setFilter("all"); setStep(""); setQuery(""); setShowText(true); keep("afs.log.text", true); };
  const nOn = (filter !== "all" ? 1 : 0) + (step ? 1 : 0) + (showText ? 0 : 1);  // filters that are on
  let lastNode: string | undefined = "\u0000";
  let lastTime = "";
  return (
    <div className="rp-log">
      {/* one row: search, the filters (a panel below) and the log's menu; filters that are on show
          as chips, each with its own × */}
      <div className="rp-log-tools">
        <input type="search" className="rp-log-search" placeholder={t("rp.search")} aria-label={t("rp.search")} value={query} onChange={(e) => setQuery(e.target.value)} />
        <button className={`small rp-filter-btn${nOn ? " on" : ""}`} aria-expanded={filtersOpen} aria-controls={panelId}
          onClick={() => setFiltersOpen(!filtersOpen)}>{nOn ? t("rp.filtersN", { n: String(nOn) }) : t("rp.filters")} ▾</button>
        <MoreMenu label={t("rp.logMenu")} items={[
          { label: t(copied === "log" ? "run.outCopied" : "rp.copyLog"), onSelect: () => copy(asText(), "log") },
          { label: t("rp.downloadLogTitle"), onSelect: () => download(`${fileName}-events.jsonl`, events.map((e) => JSON.stringify(e)).join("\n"), "application/x-ndjson") },
          { label: t(clockTime ? "rp.timeRelative" : "rp.timeClock"), onSelect: () => setClockTime(!clockTime) },
        ]} />
      </div>
      {filtersOpen && (
        <div id={panelId} className="rp-log-filters small" role="group" aria-label={t("rp.filters")}
>
          <label>{t("rp.filter")}
            <select value={filter} onChange={(e) => setFilter(e.target.value as LogKind)}>
              {(["all", "errors", "text", "tools", "flow"] as LogKind[]).map((f) => (
                <option key={f} value={f}>{t(`rp.filter.${f}`)} ({f === "all" ? lines.length : count(f)})</option>))}
            </select></label>
          <label>{t("rp.filterStepLabel")}
            <select value={step} onChange={(e) => setStep(e.target.value)}>
              <option value="">{t("rp.allSteps")}</option>
              {steps.map((s) => <option key={s} value={s}>{s}</option>)}
            </select></label>
          <div className="rp-log-checks">
          <label className="rp-toggle"><input type="checkbox" checked={showText} onChange={(e) => { setShowText(e.target.checked); keep("afs.log.text", e.target.checked); }} /> {t("rp.agentText")}</label>
          <label className="rp-toggle"><input type="checkbox" checked={byStep} onChange={(e) => { setByStep(e.target.checked); keep("afs.log.byStep", e.target.checked); }} /> {t("rp.byStep")}</label>
          </div>
        </div>)}
      {nOn > 0 && (
        <div className="rp-log-chips small" aria-label={t("rp.filtersOn")} role="group">
          {filter !== "all" && <Chip text={t("rp.chipShow", { v: t(`rp.filter.${filter}`) })} onRemove={() => setFilter("all")} />}
          {step && <Chip text={t("rp.chipStep", { v: step })} onRemove={() => setStep("")} />}
          {!showText && <Chip text={t("rp.chipNoText")} onRemove={() => { setShowText(true); keep("afs.log.text", true); }} />}
          {nOn > 1 && shown.length > 0 && <button className="link small" onClick={clearFilters}>{t("rp.logClear")}</button>}
        </div>)}
      <div className="rp-log-sum small muted">
        <span>{t("rp.linesShown", { n: String(shown.length), of: String(lines.length) })}</span>
        {errors > 0 && <button className="link small rp-err-jump" onClick={toNextError}>✗ {i18n.tn("rp.nextError", errors)}</button>}
      </div>
      <ol className="rp-lines" role="log" aria-label={t("rp.log")} ref={list}
        style={{ "--rp-tn": timeWidth(shown.map(({ e }) => when(e.ts))) } as CSSProperties}>
        {shown.map(({ e, l, node }) => {
          // the time only when it changes: the same time again is an empty cell (its title keeps it)
          const shownTime = (x: string) => { const same = x === lastTime; lastTime = x; return same ? "" : x; };
          const o = e.type === "tool" && typeof e.id === "string" ? outcomeText(outcome[e.id], t) : null;
          const head = node !== lastNode && node ? node : null;  // the step's name only when it changes
          lastNode = node;
          return (
            <li key={e.i} className={`ev ${l.cls}${o?.bad ? " err" : ""}${byStep && head ? " rp-group" : ""}${e.type === "result" || e.type === "edge" ? " rp-row1" : ""}`}
              title={e.type === "result" || e.type === "edge" ? l.text : undefined}>
              <span className="rp-t" title={fullTime(e.ts, lang)}>{shownTime(when(e.ts))}</span>
              <span className="rp-txt">
                {head && <button className="rp-lnode" title={t("rp.showStep")} onClick={() => onStep(head)}>{head}</button>}
                {e.type === "text"
                  ? <span className={`rp-said${opened.has(e.i) ? " open" : ""}`} title={opened.has(e.i) ? undefined : t("rp.clickWhole")}
                    onClick={() => setOpened((s) => { const n = new Set(s); if (n.has(e.i)) n.delete(e.i); else n.add(e.i); return n; })}>{l.text}</span>
                  : <span>{l.text}{o && <span className={o.bad ? "" : "muted"}> · {o.text}</span>}</span>}
              </span>
            </li>);
        })}
        {shown.length === 0 && <li className="muted small">{nOn || query.trim()
          ? <>{t("rp.logNoMatch")} <button className="link small" onClick={clearFilters}>{t("rp.logClear")}</button></>
          : t("rp.noLines")}</li>}
      </ol>
    </div>);
}

/** A filter that is on: its name and a × that turns it off. */
function Chip({ text, onRemove }: { text: string; onRemove: () => void }) {
  const { t } = useI18n();
  return (
    <span className="rp-log-chip">{text}
      <button className="rp-chip-x" aria-label={t("rp.chipRemove", { v: text })} title={t("rp.chipRemove", { v: text })} onClick={onRemove}>×</button></span>);
}
