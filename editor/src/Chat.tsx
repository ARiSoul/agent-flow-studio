import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, errorText } from "./api";
import { useDialog } from "./Dialog";
import { useI18n, type Lang } from "./i18n";
import { AgentIcon, Icon } from "./icons";
import { makeRunLink } from "./runLink";
import { ChatHistory, newChatId } from "./ChatHistory";
import { Markdown } from "./Markdown";
import { CommandBar, CommandsManager, useCommandForm } from "./Commands";
import type { AgentRaw, Doc, SavedCommand, Validation } from "./types";
import { changesOf } from "./libFill";
import { ProposalCard, type WsProposal } from "./WsProposals";

/** An agent proposed by the assistant for the library (saved only by the user). The library
 * window's assistant also sends the definition as YAML and the form's location. */
export type Proposal = { id: string; title: string; exists: boolean; notes: string[]; agent: AgentRaw; prompt: string;
  agent_yaml?: string; location?: string };

/** A file attached to a message (kept with the conversation: chat_files.py). */
export type Attached = { file: string; name: string; type: string; size: number };
/** A run (and a step) attached to a message: the assistant reads it with its run tools. */
export type RunRef = { id: string; step?: string | null; flow?: string };

type Item =
  | { kind: "user"; text: string; cmd?: string; files?: Attached[]; run?: RunRef }
  | { kind: "assistant" | "error" | "info"; text: string }
  | { kind: "tool"; name: string; arg: string; edit: boolean }
  | { kind: "library"; p: Proposal }
  | { kind: "proposal"; p: WsProposal }
  | { kind: "limit"; max: number };  // the message reached the turn limit: "Continue" goes on

type Event =
  | { type: "text"; text: string }
  | { type: "tool"; name: string; arg: string; edit: boolean }
  | { type: "turn"; n: number; max: number }  // model turns used so far in this message
  | { type: "done"; limit?: boolean; max_turns?: number; session_id: string; cost: number | null; turns: number; is_error: boolean;
      changed?: boolean; doc?: Doc | null; validation?: Validation; library?: Proposal[];
      proposals?: WsProposal[] }
  | { type: "error"; message: string };

const SUGGESTIONS = ["chat.suggest1", "chat.suggest2", "chat.suggest3", "chat.suggest4"] as const;
const WS_SUGGESTIONS = ["wsa.suggest1", "wsa.suggest2", "wsa.suggest3", "wsa.suggest4"] as const;
const LIB_SUGGESTIONS = ["lib.aSuggest1", "lib.aSuggest2", "lib.aSuggest3"] as const;
const END_SLACK = 40;  // px from the end that still count as "at the end"
const MAX_FILES = 5;
const MAX_MB = 5, MAX_PDF_MB = 10;
const fileUrl = (flow: string, chat: string, file: string) =>
  `/api/chats/${encodeURIComponent(flow)}/${chat}/files/${file}`;

/** The files of a message: images as thumbnails, the others as named chips (each opens it). */
function Files({ flow, chat, files, onRemove, run }: { flow: string; chat: string; files: Attached[];
  onRemove?: (f: Attached) => void; run?: RunRef }) {
  const { t } = useI18n();
  const [broken, setBroken] = useState<Record<string, boolean>>({});
  const runFlow = run?.flow ?? (flow.startsWith("@") ? undefined : flow);
  const kind = (f: Attached) => f.type.startsWith("image/") ? "IMG" : f.type === "application/pdf" ? "PDF" : "TXT";
  return (
    <div className="chat-files">
      {run && (
        <span className="chat-file">
          <a href={runFlow ? makeRunLink({ flow: runFlow, run: run.id, step: run.step ?? undefined }) : undefined}
            title={t("chat.openRun")}>
            <span className="chat-file-name run">{run.step ? t("chat.runStepAttached", { run: run.id, step: run.step })
              : t("chat.runAttached", { run: run.id })}</span></a>
        </span>)}
      {files.map((f) => (
        <span key={f.file} className="chat-file">
          <a href={fileUrl(flow, chat, f.file)} target="_blank" rel="noreferrer" title={t("chat.openFile", { name: f.name })}>
            {f.type.startsWith("image/") && !broken[f.file]
              ? <img src={fileUrl(flow, chat, f.file)} alt={f.name} onError={() => setBroken((b) => ({ ...b, [f.file]: true }))} />
              : <span className="chat-file-name">{kind(f)} · {f.name}</span>}
          </a>
          {onRemove && <button type="button" className="chat-file-x" aria-label={t("chat.attachRemove", { name: f.name })}
            title={t("chat.attachRemove", { name: f.name })} onClick={() => onRemove(f)}>✕</button>}
        </span>))}
    </div>);
}

/** The workspace assistant (Board): no flow draft; it proposes cards the person applies. */
export type WorkspaceChat = {
  onApplied: (p: WsProposal) => void; onOpenFlow: (name: string) => void; onConnectors: () => void;
};

/** The library window's assistant: no flow; its cards fill the window's form (never save). */
export type LibraryChat = {
  /** The form as it is now (unsaved edits included), or null when no agent is open. */
  form: () => { id: string; title: string; agent_yaml: string; prompt: string; location: string; is_new: boolean } | null;
  /** Puts a proposal in the form; resolves false when the person kept their own edits. */
  onFill: (p: Proposal) => Promise<boolean>;
  /** The library already holds this proposal as it is (it was saved from this card). */
  saved: (p: Proposal) => boolean;
  /** The saved agent with this id (what a "Replaces" card changes), or null. */
  current: (id: string) => { agent: AgentRaw; prompt: string } | null;
};

/** Inline `code` and ``` blocks — the rest is plain text (no HTML). */
function Rich({ text }: { text: string }) {
  const out: ReactNode[] = [];
  text.split(/```[a-z]*\n?/).forEach((part, i) => {
    if (i % 2) out.push(<pre key={i} className="mono">{part}</pre>);
    else part.split(/(`[^`\n]+`)/).forEach((s, j) =>
      out.push(s.startsWith("`") && s.endsWith("`") && s.length > 1
        ? <code key={`${i}-${j}`}>{s.slice(1, -1)}</code> : <span key={`${i}-${j}`}>{s}</span>));
  });
  return <>{out}</>;
}

/** A proposed library agent: summary, prompt on demand, and the user's "Save to library". */
function LibraryCard({ p, onSaved, library }: { p: Proposal; onSaved: () => void; library?: LibraryChat }) {
  const { t } = useI18n();
  const dialog = useDialog();
  const [state, setState] = useState<{ saved?: boolean; filled?: boolean; error?: string; busy?: boolean }>({});
  const a = p.agent;
  // the tag says what the proposal was when it was made (it does not change after a Save)
  const replaces = p.exists;
  const savedHere = library?.saved(p) ?? false;
  // a card that replaces a saved agent says what changes (what the person would lose)
  const before = library && replaces && !savedHere ? library.current(p.id) : null;
  const ch = before && changesOf(before.agent, before.prompt, p.agent, p.prompt);
  const changes = ch && [
    ch.tools.length ? `${t("insp.tools")} ${ch.tools.join(" ")}` : "",
    ch.inputs.length ? `${t("io.inputs")} ${ch.inputs.join(" ")}` : "",
    ch.outputs.length ? `${t("io.outputs")} ${ch.outputs.join(" ")}` : "",
    ch.prompt ? t("lib.aChgPrompt") : ""].filter(Boolean).join(" · ");
  const fill = async () => {
    if (!library) return;
    try { if (await library.onFill(p)) setState({ filled: true }); } catch (e) { setState({ error: errorText(e, t) }); }
  };
  const save = async () => {
    if (p.exists && !(await dialog.confirm({ title: t("lib.overwriteTitle", { name: p.id }),
      message: t("lib.overwrite"), ok: t("lib.overwriteOk"), danger: true }))) return;
    setState({ busy: true });
    try {
      await api.saveToLibrary({ id: p.id, title: p.title, agent: a, prompt: p.prompt, overwrite: p.exists });
      setState({ saved: true });
      onSaved();
    } catch (e) { setState({ error: errorText(e, t) }); }
  };
  const io = (m?: Record<string, { type?: string | null; required?: boolean | null }>) =>
    Object.entries(m ?? {}).map(([n, x]) => `${n}: ${x.type ?? "text"}${x.required === false ? ` (${t("lib.aOptional")})` : ""}`)
      .join(", ") || "—";
  return (
    <div className={`chat-lib${library ? " fill" : ""}`}>
      <div className="chat-lib-head">
        <AgentIcon icon={a.icon} size={16} /> <b>{p.title}</b> <code>{p.id}</code>
        <span className={`badge${replaces ? " warn" : ""}`}>{replaces
          ? (library ? t("lib.aReplaces", { name: p.id }) : t("chat.libReplaces")) : t("chat.libNew")}</span>
      </div>
      <p>{a.description}</p>
      <dl>
        <dt>{t("insp.tools")}</dt><dd>{(a.tools ?? []).join(", ") || "—"}</dd>
        <dt>{t("io.inputs")}</dt><dd>{io(a.inputs)}</dd>
        <dt>{t("io.outputs")}</dt><dd>{io(a.outputs)}</dd>
      </dl>
      <details><summary>{t("insp.prompt")}</summary><pre className="mono">{p.prompt}</pre></details>
      {p.notes.map((n, i) => <p key={i} className="muted small">{n}</p>)}
      {before && <p className="lib-changes small">{changes ? t("lib.aChanges", { list: changes }) : t("lib.aNoChanges")}</p>}
      {library && <p className="muted small">{t("lib.aWhere")}</p>}
      <div className="row">
        {library
          ? <>
            <button className={`small${savedHere ? "" : " primary"}`} onClick={fill}>{t("lib.aFill")}</button>
            {savedHere ? <span className="muted small">✓ {t("lib.aSavedAs", { name: p.id })}</span>
              : state.filled && <span className="ok-text">{t("lib.aFilled")}</span>}
          </>
          : state.saved
            ? <span className="ok-text">{t("lib.saved", { name: p.id })}</span>
            : <button className="small primary" disabled={state.busy} onClick={save}>{t("chat.libSave")}</button>}
        {state.error && <span className="field-err">{state.error}</span>}
      </div>
    </div>
  );
}

export function Chat({ flow, lang, doc, apply, onBusy, onLibrary, workspace, library, first, onFirstSent, ask, onAskSent }: {
  flow: string; lang: Lang; doc?: Doc; apply?: (d: Doc) => void; onBusy: (b: boolean) => void;
  /** A first message to send at once (a flow made by describing it); `onFirstSent` clears it. */
  first?: { text: string; nonce: number } | null; onFirstSent?: () => void;
  /** A question about a run to send at once ("Ask the assistant" on a failed run). */
  ask?: { text: string; run: RunRef; nonce: number } | null; onAskSent?: () => void;
  onLibrary: () => void; workspace?: WorkspaceChat;  // flow = "@workspace" then
  library?: LibraryChat;  // flow = "@library" then
}) {
  const { t } = useI18n();
  const [items, setItems] = useState<Item[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [session, setSession] = useState<string | null>(null);
  const [cost, setCost] = useState(0);
  const [turn, setTurn] = useState<{ n: number; max: number } | null>(null);
  const abort = useRef<AbortController | null>(null);
  // files attached to the next message: uploaded at once into this conversation's folder
  const [att, setAtt] = useState<Attached[]>([]);
  const [attBusy, setAttBusy] = useState(0);
  const [attErr, setAttErr] = useState<string | null>(null);
  const [drag, setDrag] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const docRef = useRef(doc);
  docRef.current = doc;
  // saved commands: a message + instructions sent with it (the active one goes with the next send)
  const [commands, setCommands] = useState<SavedCommand[]>([]);
  const [active, setActive] = useState<SavedCommand | null>(null);
  const [manage, setManage] = useState(false);
  const [cmdError, setCmdError] = useState<string | null>(null);
  const commandForm = useCommandForm();
  const loadCommands = () => api.commands().then(setCommands).catch((e) => setCmdError(errorText(e, t)));
  useEffect(() => { loadCommands(); }, []); // eslint-disable-line react-hooks/exhaustive-deps -- once
  const applyCommand = (c: SavedCommand) => { setInput(c.text); setActive(c); };
  const saveCommand = async (text: string) => {
    setCmdError(null);
    try {
      const c = await commandForm({ text, name: text.split("\n")[0].slice(0, 40) });
      if (c) await loadCommands();
    } catch (e) { setCmdError(errorText(e, t)); }
  };

  // history: one conversation at a time, saved after each reply (runs/chats/<flow>/<id>.json)
  const [chatId, setChatId] = useState<string>(newChatId);
  const [title, setTitle] = useState("");
  const [history, setHistory] = useState(false);
  const pending = useRef(false);  // the conversation changed and is not saved yet
  const openChat = async (id: string) => {
    try {
      const c = await api.chat(flow, id);
      atEnd.current = true; setAway(false); setNewer(false); setChatId(c.id); setTitle(c.title); setItems(c.items as Item[]); setSession(c.session_id);
      setCost(c.cost); setActive(null); setAtt([]); setAttErr(null);
    } catch (e) { push({ kind: "error", text: errorText(e, t) }); }
  };
  const newChat = () => { atEnd.current = true; setAway(false); setNewer(false); setChatId(newChatId()); setTitle(""); setItems([]); setSession(null); setCost(0); setAtt([]); setAttErr(null); };
  const attach = async (list: File[]) => {
    setAttErr(null);
    if (!list.length) return;
    if (att.length + list.length > MAX_FILES) { setAttErr(t("chat.attachTooMany", { n: String(MAX_FILES) })); return; }
    for (const f of list) {
      const mb = f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf") ? MAX_PDF_MB : MAX_MB;
      if (f.size > mb * 1024 * 1024) { setAttErr(t("chat.attachTooBig", { name: f.name, mb: String(mb) })); continue; }
      setAttBusy((n) => n + 1);
      try {
        const r = await fetch(`/api/chats/${encodeURIComponent(flow)}/${chatId}/files?name=${encodeURIComponent(f.name || "pasted.png")}`, {
          method: "PUT", body: f, headers: { "X-Flow-Editor": "1" } });
        if (!r.ok) {
          let why = r.statusText;
          try { why = (await r.json()).detail ?? why; } catch { /* not JSON */ }
          throw new Error(why);
        }
        const got = (await r.json()) as Attached;
        setAtt((p) => p.some((x) => x.file === got.file) ? p : [...p, got]);
      } catch (e) { setAttErr(t("chat.attachFailed", { name: f.name, error: errorText(e, t) })); }
      finally { setAttBusy((n) => n - 1); }
    }
  };
  useEffect(() => {  // the flow's last conversation, if there is one
    api.chats(flow).then((cs) => { if (cs.length) openChat(cs[0].id); }).catch(() => undefined);
  }, [flow]); // eslint-disable-line react-hooks/exhaustive-deps -- once per flow (Chat is keyed by flow)
  useEffect(() => {
    if (busy || !pending.current || !items.length) return;
    pending.current = false;
    const first = items.find((i) => i.kind === "user");
    const name = title || (first ? first.text.split("\n")[0].slice(0, 80) : "");
    if (!title && name) setTitle(name);
    api.saveChat(flow, chatId, { title: name, session_id: session, cost, items })
      .catch((e) => push({ kind: "error", text: t("chat.notSaved", { error: errorText(e, t) }) }));
  }, [busy, items, session, cost, title, chatId, flow]); // eslint-disable-line react-hooks/exhaustive-deps

  // The conversation follows its end while the person reads the end. Scrolled up, it keeps their
  // place and offers "Go to the end". A tab hidden with display:none loses its scroll (and a
  // conversation loaded while hidden never got one), so it is set again when the tab shows.
  const log = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);
  const place = useRef(0);
  const [away, setAway] = useState(false);
  const [newer, setNewer] = useState(false);
  const toEnd = () => { const el = log.current; if (el) el.scrollTop = el.scrollHeight; };
  const onScroll = () => {
    const el = log.current;
    if (!el || !el.clientHeight) return;
    const at = el.scrollHeight - el.scrollTop - el.clientHeight < END_SLACK;
    atEnd.current = at; place.current = el.scrollTop;
    setAway(!at);
    if (at) setNewer(false);
  };
  useEffect(() => { if (atEnd.current) toEnd(); else setNewer(true); }, [items, busy]);
  useEffect(() => {
    const el = log.current;
    if (!el) return;
    let shown = el.clientHeight > 0;
    const ro = new ResizeObserver(() => {
      const now = el.clientHeight > 0;
      if (now && !shown) { if (atEnd.current) toEnd(); else el.scrollTop = place.current; }
      else if (now && atEnd.current) toEnd();  // a taller message or a smaller panel
      shown = now;
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  useEffect(() => () => abort.current?.abort(), []);
  const push = (it: Item) => setItems((p) => [...p, it]);
  const setB = (b: boolean) => { setBusy(b); onBusy(b); };

  const send = async (text: string, run?: RunRef) => {
    const files = att;
    const msg = text.trim() || (files.length ? t("chat.lookAtFiles") : "");
    if (!msg || busy || attBusy) return;
    setInput("");
    setAtt([]); setAttErr(null);
    const cmd = active;
    setActive(null);
    atEnd.current = true;  // a sent message is read at the end, with its answer
    push({ kind: "user", text: msg, cmd: cmd?.name, ...(files.length ? { files } : {}), ...(run ? { run } : {}) });
    pending.current = true;
    setTurn(null);
    setB(true);
    const ctrl = new AbortController();
    abort.current = ctrl;
    try {
      const base = { message: msg, session_id: session, lang, command: cmd?.id ?? null,
        chat_id: chatId, files: files.map((f) => f.file), ...(run && !library ? { run } : {}) };
      const url = library ? "/api/assist/library" : workspace ? "/api/assist/workspace" : "/api/assist";
      const r = await fetch(url, {
        method: "POST", signal: ctrl.signal,
        headers: { "Content-Type": "application/json", "X-Flow-Editor": "1" },
        body: JSON.stringify(library ? { ...base, form: library.form() } : workspace ? base
          : { flow, ...base, ...docRef.current }),
      });
      if (!r.ok || !r.body) throw new Error((await r.text()) || r.statusText);
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let nl;
        while ((nl = buf.indexOf("\n")) >= 0) {
          const line = buf.slice(0, nl).trim();
          buf = buf.slice(nl + 1);
          if (!line) continue;
          const ev = JSON.parse(line) as Event;
          if (ev.type === "text") push({ kind: "assistant", text: ev.text });
          else if (ev.type === "tool") push({ kind: "tool", name: ev.name, arg: ev.arg, edit: ev.edit });
          else if (ev.type === "turn") setTurn({ n: ev.n, max: ev.max });
          else if (ev.type === "error") push({ kind: "error", text: ev.message });
          else if (ev.type === "done") {
            setSession(ev.session_id);
            setCost((c) => c + (ev.cost ?? 0));
            if (ev.is_error) push({ kind: "error", text: t("chat.endedWithError") });
            if (ev.limit) push({ kind: "limit", max: ev.max_turns ?? ev.turns });
            for (const p of ev.library ?? []) push({ kind: "library", p });
            for (const p of ev.proposals ?? []) push({ kind: "proposal", p });
            if (ev.changed && ev.doc && ev.validation && apply) {
              apply(ev.doc);
              push({ kind: "info", text: (ev.validation.ok ? t("chat.applied")
                : t("chat.appliedWithProblems", { n: ev.validation.errors.length })) + t("chat.undoHint") });
            }
          }
        }
      }
    } catch (e) {
      if ((e as Error).name !== "AbortError") push({ kind: "error", text: String(e) });
      else push({ kind: "info", text: t("chat.interrupted") });
    } finally {
      abort.current = null;
      setB(false);
    }
  };
  // the goal of a flow made by describing it: sent once, as the person's first message
  const sentFirst = useRef<number | null>(null);
  useEffect(() => {
    if (!first || sentFirst.current === first.nonce || !doc) return;
    sentFirst.current = first.nonce;
    onFirstSent?.();
    send(t("new.firstMessage", { goal: first.text }));
  }, [first, doc]);  // eslint-disable-line react-hooks/exhaustive-deps -- once per goal
  // a question about a run: sent once, when nothing else is being sent
  const sentAsk = useRef<number | null>(null);
  useEffect(() => {
    if (!ask || sentAsk.current === ask.nonce || busy) return;
    sentAsk.current = ask.nonce;
    onAskSent?.();
    send(ask.text, ask.run);
  }, [ask, busy]);  // eslint-disable-line react-hooks/exhaustive-deps -- once per question

  return (
    <div className={`chat${drag ? " drag" : ""}`}
      onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setDrag(true); } }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDrag(false); }}
      onDrop={(e) => { if (!e.dataTransfer.files.length) return; e.preventDefault(); setDrag(false); attach([...e.dataTransfer.files]); }}>
      {drag && <div className="chat-drop" aria-hidden="true">{t("chat.dropHere")}</div>}
      <div ref={log} onScroll={onScroll} className="chat-log" role="log" aria-live="polite" aria-label={t("chat.logLabel")}>
        {items.length === 0 && (
          <div className="chat-empty">
            <p>{t(library ? "lib.aIntro" : workspace ? "wsa.intro" : "chat.intro")}</p>
            {/* a new flow (one step, no gates): the first suggestion builds it from a sentence */}
            {!workspace && !library && doc && Object.keys(doc.spec.agents).length <= 1 && !Object.keys(doc.spec.gates ?? {}).length && (
              <button className="suggest suggest-first" onClick={() => {
                setInput(t("chat.buildFor"));
                setTimeout(() => { const el = document.querySelector<HTMLTextAreaElement>(`textarea[aria-label="${t("chat.inputLabel")}"]`);
                  el?.focus(); el?.setSelectionRange(el.value.length, el.value.length); }, 0);
              }}>{t("chat.buildFor")}</button>)}
            {(library ? LIB_SUGGESTIONS : workspace ? WS_SUGGESTIONS : SUGGESTIONS).map((s) => <button key={s} className="suggest" onClick={() => send(t(s))}>{t(s)}</button>)}
          </div>
        )}
        {items.map((it, i) => it.kind === "tool"
          ? <div key={i} className={`chat-tool${it.edit ? " edit" : ""}`}>{it.edit ? "✎" : "·"} {it.name} {it.arg && <code>{it.arg}</code>}</div>
          : it.kind === "library" ? <LibraryCard key={i} p={it.p} onSaved={onLibrary} library={library} />
          : it.kind === "limit" ? (
            <div key={i} className="chat-msg limit">
              <span>{t("chat.limit", { max: it.max })}</span>
              {i === items.length - 1 && !busy && <button className="small primary"
                onClick={() => send(t("chat.continueMessage"))}>{t("chat.continue")}</button>}
            </div>)
          : it.kind === "proposal" ? (workspace
            ? <ProposalCard key={i} p={it.p} onApplied={workspace.onApplied} onOpenFlow={workspace.onOpenFlow}
              onConnectors={workspace.onConnectors} />
            : null)
          : it.kind === "user" ? (
            <div key={i} className="chat-msg user">
              {it.cmd && <span className="cmd-used">⌘ {it.cmd}</span>}
              {(it.files || it.run) && <Files flow={flow} chat={chatId} files={it.files ?? []} run={it.run} />}
              <Rich text={it.text} />
              <button className="cmd-save-msg" title={t("cmd.saveFromMessage")} aria-label={t("cmd.saveFromMessage")}
                onClick={() => saveCommand(it.text)}>☆</button>
            </div>)
          : it.kind === "assistant" ? <div key={i} className="chat-msg assistant"><Markdown text={it.text} /></div>
          : <div key={i} className={`chat-msg ${it.kind}`}><Rich text={it.text} /></div>)}
        {busy && <div className="chat-tool">{t("chat.thinking")}{turn
          ? ` ${t("chat.turns", { n: turn.n, max: turn.max })}` : ""}</div>}
        {away && <button type="button" className="chat-jump" onClick={() => { atEnd.current = true; toEnd(); }}>
          ↓ {t(newer ? "chat.toEndNew" : "chat.toEnd")}</button>}
      </div>
      <div className="chat-input">
        <CommandBar commands={commands} active={active?.id ?? null} onUse={applyCommand} onManage={() => setManage(true)} />
        {active && (
          <div className="cmd-active">
            <span>⌘ <b>{active.name}</b>{active.instructions ? ` · ${t("cmd.withInstructions")}` : ""}</span>
            <button className="small" onClick={() => setActive(null)} title={t("cmd.detach")} aria-label={t("cmd.detach")}>✕</button>
          </div>)}
        {cmdError && <span className="field-err">{cmdError}</span>}
        {(att.length > 0 || attBusy > 0) && <div className="chat-att">
          <Files flow={flow} chat={chatId} files={att} onRemove={(f) => setAtt((p) => p.filter((x) => x.file !== f.file))} />
          {attBusy > 0 && <span className="muted small" role="status">{t("chat.attaching")}</span>}
        </div>}
        {attErr && <span className="field-err small" role="alert">{attErr}</span>}
        <div className="chat-row">
          <button type="button" className="small chat-attach" onClick={() => picker.current?.click()} disabled={busy}
            title={t("chat.attachTitle")} aria-label={t("chat.attachLabel")}><Icon id="paperclip" size={16} /></button>
          <input ref={picker} type="file" multiple hidden accept="image/png,image/jpeg,image/gif,image/webp,application/pdf,text/*,.log,.txt,.md,.json,.yaml,.yml,.csv,.xml,.py,.ts,.tsx,.js"
            onChange={(e) => { attach([...(e.target.files ?? [])]); e.target.value = ""; }} />
          <textarea rows={3} value={input} placeholder={t("chat.placeholderFiles")} aria-label={t("chat.inputLabel")}
            onChange={(e) => setInput(e.target.value)}
            onPaste={(e) => { const fs = [...e.clipboardData.files]; if (fs.length) { e.preventDefault(); attach(fs); } }}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); } }} />
          {busy
            ? <button className="small danger" onClick={() => abort.current?.abort()}>{t("chat.stop")}</button>
            : <button className="small primary" disabled={(!input.trim() && !att.length) || attBusy > 0} onClick={() => send(input)}>{t("chat.send")}</button>}
        </div>
        <div className="chat-actions">
          <span className="muted small">{cost > 0 ? t("chat.cost", { cost: cost.toFixed(3) }) : ""}</span>
          <button className="small" onClick={() => saveCommand(input)} title={t("cmd.saveTitle")}>{t("cmd.save")}</button>
          <button className="small" disabled={busy} onClick={() => setHistory(true)}
            title={t("chat.historyTitle")}>{t("chat.history")}</button>
          <button className="small" disabled={busy || !items.length} onClick={newChat}
            title={t("chat.newConversationTitle")}>{t("chat.newConversation")}</button>
        </div>
      </div>
      {manage && <CommandsManager commands={commands} onChange={loadCommands} onUse={applyCommand}
        onClose={() => setManage(false)} />}
      {history && <ChatHistory flow={flow} current={chatId} onOpen={(id) => { setHistory(false); openChat(id); }}
        onRenamed={(id, name) => { if (id === chatId) setTitle(name); }}
        onDeleted={(id) => { if (id === chatId) newChat(); }} onClose={() => setHistory(false)} />}
    </div>
  );
}
