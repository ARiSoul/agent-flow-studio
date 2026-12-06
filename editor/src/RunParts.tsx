// Small parts shared by the views of the Run panel.
import { answeredCount, optionsOf, splitQuestions, type Answers } from "./questions";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ContextMenu, type MenuItem, type MenuState } from "./ContextMenu";
import { useI18n, type I18n } from "./i18n";
import { Markdown } from "./Markdown";
import { GrowingTextarea } from "./fields";
import { kindOf, type FileRef } from "./runFiles.ts";

export const statusText = (i18n: I18n, s: unknown) => i18n.tOr(`run.status.${String(s)}`, String(s));
export const RUN_ICON: Record<string, string> = { running: "●", gate: "⏸", paused: "⏸", decided: "⧗", error: "✗", stopped: "■", done: "✓", lost: "?" };
export const pretty = (v: unknown) => (typeof v === "string" ? v : JSON.stringify(v, null, 2));
/** A file of a run (GET /api/runs/<run>/files) and how to show it. */
export type RunFile = { path: string; size: number; kind: "image" | "video" | "text" | "other" };
const IMAGE = /\.(png|jpe?g|gif|webp|svg)$/i;
const VIDEO = /\.(mp4|m4v|mov|webm)$/i;
/** The URL of a run file's bytes (the server checks it stays in the run's files). */
export const fileUrl = (run: string, path: string) => `/api/runs/${encodeURIComponent(run)}/file?path=${encodeURIComponent(path)}`;
/** A `file` output ({name, path, size}) that is an image or a video: its kind and path. */
export function mediaOf(v: unknown): { kind: "image" | "video"; path: string } | null {
  const p = v && typeof v === "object" && typeof (v as { path?: unknown }).path === "string" ? (v as { path: string }).path : null;
  return !p ? null : IMAGE.test(p) ? { kind: "image", path: p } : VIDEO.test(p) ? { kind: "video", path: p } : null;
}
/** A run file shown in the viewer (one of a gallery). */
export type ViewMedia = { kind: "image" | "video" | "text"; url: string };
export type ViewItem = { title: string; media?: ViewMedia };
/** The files of an output as the viewer's items (files it cannot show come as a download). */
export const viewItems = (run: string, files: FileRef[]): ViewItem[] => files.map((f) => {
  const k = kindOf(f.path);
  return { title: f.name, media: k === "other" ? undefined : { kind: k, url: fileUrl(run, f.path) } };
});
const ZOOMS = [0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4, 6, 8];
export const oneLine = (v: unknown, n = 90) => { const s = pretty(v).replace(/\s+/g, " ").trim(); return s.length > n ? `${s.slice(0, n)}…` : s; };

export function clock(ts: number | undefined, lang: string): string {
  return ts ? new Date(ts * 1000).toLocaleTimeString(lang, { hour: "numeric", minute: "2-digit" }) : "";
}
export function when(ts: number | undefined, lang: string): string {
  if (!ts) return "";
  const d = new Date(ts * 1000), now = new Date();
  return d.toDateString() === now.toDateString() ? clock(ts, lang)
    : d.toLocaleDateString(lang, { day: "2-digit", month: "short" }) + " " + clock(ts, lang);
}
export const fullTime = (ts: number | undefined, lang: string) => (ts ? new Date(ts * 1000).toLocaleString(lang) : "");

/** The colored state of a run: an icon and a word (never color alone). */
export function StatusChip({ status, big }: { status: string; big?: boolean }) {
  const i18n = useI18n();
  return <span className={`rp-chip st-${status}${big ? " big" : ""}`}>
    <span aria-hidden="true">{RUN_ICON[status] ?? "•"}</span> {statusText(i18n, status)}</span>;
}

/** A long text, cut to a few lines, with "Show more". */
export function Clamp({ children, lines = 4 }: { children: ReactNode; lines?: number }) {
  const { t } = useI18n();
  const ref = useRef<HTMLDivElement>(null);
  const [long, setLong] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => { const el = ref.current; if (el && !open) setLong(el.scrollHeight > el.clientHeight + 4); });
  return <div className="rp-clamp-wrap">
    <div ref={ref} className={`rp-clamp${open ? " open" : ""}`} style={{ maxHeight: open ? undefined : `${lines * 1.35}em` }}>{children}</div>
    {(long || open) && <button className="link small" aria-expanded={open} onClick={() => setOpen(!open)}>
      {t(open ? "rp.less" : "rp.more")}</button>}
  </div>;
}

/** A "⋯" button that opens a small menu of labelled actions. */
export function MoreMenu({ label, items, className, children }: { label: string; items: MenuItem[]; className?: string; children?: ReactNode }) {
  const [menu, setMenu] = useState<MenuState | null>(null);
  return <>
    <button className={`${children ? "" : "icon "}small ${className ?? ""}`} aria-haspopup="menu" aria-label={label} title={label}
      onClick={(e) => { const r = (e.currentTarget as HTMLElement).getBoundingClientRect(); setMenu({ x: r.right - 180, y: r.bottom + 2, title: label, items }); }}>{children ?? "⋯"}</button>
    {menu && <ContextMenu menu={menu} onClose={() => setMenu(null)} />}
  </>;
}

/** One output (or file) in a large view: Markdown formatted (or the plain text), with copy and download. */
/** A human gate waits on this output: the person answers its questions here, under each one. */
export type GateReply = {
  label: string; answers: Answers; setAnswers: (f: (a: Answers) => Answers) => void;
  note: string; setNote: (s: string) => void; onDecide: (d: "approve" | "reject" | "answer") => void;
};

export function OutputViewer({ title: title0, value, md, media: media0, items, at = 0, copied, onClose, onCopy, onDownload, reply }: {
  title: string; value: unknown; md: boolean; copied: boolean; onClose: () => void; onCopy: () => void; onDownload: () => void;
  reply?: GateReply;
  /** A run file to show as it is: an image (fit or real size), a video, or text with line numbers. */
  media?: ViewMedia;
  /** Several files to move through with ← → (an output's files), starting at `at`. */
  items?: ViewItem[]; at?: number;
}) {
  const { t } = useI18n();
  const [raw, setRaw] = useState(typeof value === "string" ? !md : false);
  const [i, setI] = useState(Math.min(at, Math.max(0, (items?.length ?? 1) - 1)));
  const cur = items?.[i];
  const title = cur?.title ?? title0;
  const media = items ? cur?.media : media0;
  const many = (items?.length ?? 0) > 1;
  const vector = /\.svg$/i.test(title);  // drawn at any size, with its own background
  const [zoom, setZoom] = useState<number | null>(null);  // null: fit the window
  const img = useRef<HTMLImageElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const [text, setText] = useState<string | null>(null);
  const url = media?.url, kind = media?.kind;
  useEffect(() => { setZoom(null); setText(null); }, [i]);
  useEffect(() => {
    if (kind !== "text" || !url) return;
    fetch(url).then((r) => (r.ok ? r.text() : "")).then((x) => setText(x.slice(0, 400_000))).catch(() => setText(""));
  }, [kind, url]);
  const move = (d: number) => items && setI((x) => (x + d + items.length) % items.length);
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const all = document.querySelectorAll(".modal-box.out-viewer");
      if (all[all.length - 1] !== box.current) return;  // another viewer is on top of this one
      if (e.key === "Escape") { onClose(); return; }
      const typing = e.target instanceof HTMLElement && e.target.closest("textarea, input, select, [contenteditable]");
      if (!many || typing) return;
      if (e.key === "ArrowLeft") { e.preventDefault(); move(-1); }
      else if (e.key === "ArrowRight") { e.preventDefault(); move(1); }
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  });
  /** The scale the image shows at now (fit: its drawn width over its own). */
  const scaleNow = () => {
    const el = img.current;
    return zoom ?? (el && el.naturalWidth ? el.clientWidth / el.naturalWidth : 1);
  };
  const zoomBy = (d: 1 | -1) => {
    const now = scaleNow();
    const next = d > 0 ? ZOOMS.find((z) => z > now + 0.01) : [...ZOOMS].reverse().find((z) => z < now - 0.01);
    setZoom(next ?? (d > 0 ? ZOOMS[ZOOMS.length - 1] : ZOOMS[0]));
  };
  const natural = img.current?.naturalWidth || 0;
  const save = () => {
    if (!media) { onDownload(); return; }
    const a = document.createElement("a");
    a.href = media.url; a.download = title; a.click();
  };
  const fileOnly = items && !media;  // a file the viewer cannot show: download it
  const text0 = pretty(value);
  const parts = useMemo(() => (reply && typeof value === "string" ? splitQuestions(value) : []), [reply, value]);
  const nQ = parts.filter((p) => p.question).length;
  const answered = reply ? answeredCount(reply.answers) : 0;
  const canSend = !!reply && (reply.note.trim() !== "" || answered > 0);
  const answering = !!reply && !raw && !media && typeof value === "string";
  return (
    <div className="modal" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={box} className="modal-box out-viewer" role="dialog" aria-label={title}>
        <div className="panel-head">
          <h2><code>{title}</code></h2>
          {many && <span className="ov-nav" role="group" aria-label={t("rp.viewFiles")}>
            <button className="small" onClick={() => move(-1)} aria-label={t("rp.prevFile")} title={`${t("rp.prevFile")} (←)`}>‹</button>
            <span className="small muted" aria-live="polite">{t("rp.fileNofM", { n: String(i + 1), of: String(items!.length) })}</span>
            <button className="small" onClick={() => move(1)} aria-label={t("rp.nextFile")} title={`${t("rp.nextFile")} (→)`}>›</button>
          </span>}
          {media?.kind === "image" && <span className="ov-zoom" role="group" aria-label={t("rp.zoom")}>
            <button className="small" onClick={() => zoomBy(-1)} aria-label={t("rp.zoomOut")} title={t("rp.zoomOut")}>−</button>
            <button className="small" aria-pressed={zoom === null} onClick={() => setZoom(null)} title={t("rp.imgFitTitle")}>{t("rp.imgFit")}</button>
            <button className="small" aria-pressed={zoom === 1} onClick={() => setZoom(1)} title={t("rp.imgRealTitle")}>100%</button>
            <button className="small" onClick={() => zoomBy(1)} aria-label={t("rp.zoomIn")} title={t("rp.zoomIn")}>+</button>
            {zoom !== null && zoom !== 1 && <span className="small muted">{Math.round(zoom * 100)}%</span>}
          </span>}
          {media && <button className="small" onClick={() => window.open(media.url, "_blank", "noopener")} title={t("rp.newTabTitle")}>{t("rp.newTab")} ↗</button>}
          {!media && !fileOnly && (md || typeof value !== "string") && <button className="small" onClick={() => setRaw((x) => !x)}>{t(raw ? "run.viewFormatted" : "run.viewRaw")}</button>}
          {media?.kind !== "image" && media?.kind !== "video" && !fileOnly && <button className="small" onClick={onCopy}>{t(copied ? "run.outCopied" : "run.outCopy")}</button>}
          <button className="small" onClick={save}>{t("run.outDownload")}</button>
          <button className="small" onClick={onClose}>{t("conn.close")}</button>
        </div>
        <div className="out-viewer-body">
          {fileOnly ? <p className="muted">{t("rp.fileNoView")}</p>
            : media?.kind === "image" ? (
            <div className={`rp-img-view${zoom !== null ? " full" : ""}${vector ? "" : " pixel"}`} onDoubleClick={() => setZoom(zoom === null ? 1 : null)}>
              <img ref={img} key={media.url} src={media.url} alt={title} className={vector ? undefined : "checker"}
                style={zoom !== null && natural ? { width: natural * zoom } : undefined} />
            </div>)
            : media?.kind === "video" ? <video src={media.url} controls className="rp-video" />
            : media?.kind === "text" ? (text === null ? <p className="muted small">…</p> : (
              <table className="rp-code mono small"><tbody>{text.replace(/\r?\n$/, "").split(/\r?\n/).map((l, n) => (
                <tr key={n}><td className="ln">{n + 1}</td><td className="tx">{l}</td></tr>))}</tbody></table>))
            : answering ? <div className="q-doc">{parts.map((p, n) => (
              <div key={n}>
                <Markdown text={p.md} />
                {p.question && p.key && <GrowingTextarea minRows={1} className="q-answer" value={reply!.answers[p.key]?.answer ?? ""}
                  aria-label={t("rp.qAnswerTo", { q: p.question })} placeholder={t("rp.qAnswer")}
                  onChange={(e) => { const answer = e.target.value; const k = p.key!, q = p.question!;
                    const options = optionsOf(parts, n);
                    reply!.setAnswers((a) => ({ ...a, [k]: { question: q, answer, options } })); }} />}
              </div>))}</div>
            : typeof value === "string" ? (raw ? <pre className="mono">{text0}</pre> : <Markdown text={value} />)
            : raw ? <pre className="mono">{text0}</pre> : <JsonTree value={value} />}
        </div>
        {reply && (
          <div className="q-foot">
            <div className="small"><b>{reply.label}</b>{nQ > 0 && <span className="muted"> · {t("rp.qCount", { n: String(answered), of: String(nQ) })}</span>}</div>
            <GrowingTextarea minRows={1} value={reply.note} aria-label={t("rp.gateCommentLabel")} placeholder={t("rp.qNote")}
              onChange={(e) => reply.setNote(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && canSend) { e.preventDefault(); reply.onDecide("answer"); } }} />
            <div className="row">
              <button className="primary small" onClick={() => reply.onDecide("approve")}>{t("run.approve")}</button>
              <button className="small" aria-disabled={!canSend} onClick={() => canSend && reply.onDecide("answer")}
                title={canSend ? t("rp.answerTitle") : t("rp.answerNeedsText")}>{t("rp.sendAnswer")}</button>
              <span className="grow" />
              <button className="danger-text small" onClick={() => reply.onDecide("reject")} title={t("rp.rejectTitle")}>{t("rp.reject")}</button>
            </div>
          </div>)}
      </div>
    </div>
  );
}

/** A JSON value as a tree: objects and lists fold, the first two levels start open. */
export function JsonTree({ value, depth = 0, name }: { value: unknown; depth?: number; name?: string }) {
  const label = name !== undefined ? <span className="jt-key">{name}: </span> : null;
  if (value === null || typeof value !== "object") {
    const cls = typeof value === "string" ? "jt-str" : typeof value === "number" ? "jt-num" : "jt-lit";
    return <div className="jt-row">{label}<span className={cls}>{JSON.stringify(value)}</span></div>;
  }
  const list = Array.isArray(value);
  const entries = list ? (value as unknown[]).map((v, i) => [String(i), v] as const) : Object.entries(value as Record<string, unknown>);
  return (
    <details className="jt" open={depth < 2}>
      <summary>{label}<span className="muted">{list ? `[${entries.length}]` : `{${entries.length}}`}</span></summary>
      <div className="jt-kids">{entries.map(([k, v]) => <JsonTree key={k} value={v} depth={depth + 1} name={k} />)}</div>
    </details>);
}

/** Copy to the clipboard with a short "Copied" state per key. */
export function useCopy(): [string | null, (text: string, key: string) => void] {
  const [copied, setCopied] = useState<string | null>(null);
  const copy = (text: string, key: string) => {
    navigator.clipboard?.writeText(text).then(() => {
      setCopied(key);
      setTimeout(() => setCopied((c) => (c === key ? null : c)), 1500);
    }).catch(() => undefined);
  };
  return [copied, copy];
}

export function download(name: string, text: string, type = "text/plain") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
