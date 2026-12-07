import { EnvKindContext } from "./envKind";
import { reveal } from "./Section";
import { BuildGuide, guideHidden, setGuideHidden } from "./BuildGuide";
import { localizeServer } from "./i18n/server";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type DragEvent } from "react";
import { clampSize, DEFAULT_SIZES, loadSizes, saveSizes, Splitter, type PanelSizes } from "./Splitter";
import { Background, Controls, MiniMap, ReactFlow, ReactFlowProvider, useReactFlow, useUpdateNodeInternals } from "@xyflow/react";
import { ArrangeCtx, ARRANGE_ICON } from "./arrange.ts";
import { api } from "./api";
import { Chat, type RunRef } from "./Chat";
import { Connections } from "./Connections";
import { Providers } from "./Providers";
import { StudioWindow } from "./StudioWindow";
import { openSchedules, Schedules } from "./Schedules";
import { useScheduleAttention, useScheduleNotices } from "./ScheduleCards";
import { ContextMenu, type MenuState } from "./ContextMenu";
import { useDialog } from "./Dialog";
import { Icon } from "./icons";
import { LibraryManager, locLabel } from "./LibraryManager";
import { parseRunLink } from "./runLink";
import { CONTEXT_NODE, RunPanel, type RunRequest, type Trace } from "./RunPanel";
import { Inspector } from "./Inspector";
import { Board } from "./Board";
import { useWorkspaceActions, WorkspaceBar } from "./Workspaces";
import { Prefs } from "./appParts/Prefs";
import { Palette } from "./appParts/Palette";
import { useI18n } from "./i18n";
import { useTheme } from "./theme";
import { clone, ensureLayout, NODE_STYLES, type NodeStyle, newAgent, newGate, removeNode, tidy, uniqueName } from "./model";
import { INPUTS_NODE, nodeTypes } from "./nodes";
import type { Catalog, Doc, FlowSummary, FlowTemplate, LibraryAgent, Selection, Validation } from "./types";
import { useCanvasGraph } from "./appParts/graph";
import { useNodeActions } from "./appParts/nodeActions";
import { useLibraryActions } from "./appParts/libraryActions";
import { useCanvasMenus } from "./appParts/menus";
import { useFlowFiles } from "./appParts/flowFiles";
import { useCCFiles } from "./appParts/ccFiles";
import { ccKeepSelection, listCC, mergeFlows } from "./ccFlow";
import { MoveToCC } from "./MoveToCC";
import { ccDropEdges, ccNewStep, ccRemoveStep } from "./ccEdit";
import { CCRunWindow } from "./CCRun";
import { FIT, firstView, freeSpot, linkAfter, withPlaceholderWarnings } from "./appParts/layoutHelpers";
import { useCanvasHandlers } from "./appParts/canvasHandlers";
import { useShortcuts } from "./appParts/shortcuts";
import { type Clip, PALETTE, type PaletteKind, type Panel, DATA_LINKS_KEY, LAST_FLOW_KEY, VIEW_KEY, HIDDEN_KEY, LocationBadge } from "./appParts/shared";

function Editor() {
  const rf = useReactFlow();
  const { t, tn, lang } = useI18n();
  const { theme, setTheme, base } = useTheme();
  // node style: a preference of this browser, not part of the flow
  const [nodeStyle, setNodeStyleState] = useState<NodeStyle>(() => {
    const v = localStorage.getItem("afs.nodeStyle");
    return NODE_STYLES.includes(v as NodeStyle) ? (v as NodeStyle) : "card";
  });
  const setNodeStyle = (s: NodeStyle) => {
    setNodeStyleState(s);
    try { localStorage.setItem("afs.nodeStyle", s); } catch { /* storage not available */ }
    setTimeout(() => rf.fitView(FIT), 80);
  };
  const dialog = useDialog();
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [flows, setFlows] = useState<FlowSummary[]>([]);
  const [templates, setTemplates] = useState<FlowTemplate[]>([]);
  const [library, setLibrary] = useState<LibraryAgent[]>([]);
  const [current, setCurrent] = useState<string | null>(null);
  const [doc, setDoc] = useState<Doc | null>(null);
  const [saved, setSaved] = useState<string>("");
  const [sel, setSel] = useState<Selection>(null);
  const [val, setVal] = useState<Validation | null>(null);
  const [tab, setTab] = useState<"problems" | "flow">("problems");
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  const [right, setRightTab] = useState<"props" | "chat" | "run">("props");
  // the flow editor, or the board of the workspace's flows (a preference of this browser)
  const [view, setViewState] = useState<"flow" | "board">(() => (localStorage.getItem(VIEW_KEY) === "board" ? "board" : "flow"));
  const setView = (v: "flow" | "board") => {
    setViewState(v);
    try { localStorage.setItem(VIEW_KEY, v); } catch { /* storage not available */ }
    if (v === "flow") setTimeout(() => rf.fitView(FIT), 80);
  };
  // panels hidden by the user (this browser): palette, right panel, bottom panel
  const [hidden, setHidden] = useState<Record<Panel, boolean>>(() => {
    try { return { pal: false, insp: false, bottom: true, ...JSON.parse(localStorage.getItem(HIDDEN_KEY) ?? "{}") }; }
    catch { return { pal: false, insp: false, bottom: true }; }
  });
  const togglePanel = (p: Panel, show?: boolean) => setHidden((h) => {
    const n = { ...h, [p]: show === undefined ? !h[p] : !show };
    if (n[p] === h[p]) return h;
    try { localStorage.setItem(HIDDEN_KEY, JSON.stringify(n)); } catch { /* storage not available */ }
    setTimeout(() => rf.fitView({ ...FIT, duration: 150 }), 60);
    return n;
  });
  /** Opens a tab of the right panel (and shows the panel when it is hidden). */
  const setRight = (tab: "props" | "chat" | "run") => { setRightTab(tab); togglePanel("insp", true); };
  const [trace, setTrace] = useState<Trace>({ nodes: {}, edges: {} });
  const [assistBusy, setAssistBusy] = useState(false);
  const [showConns, setShowConns] = useState(false);
  const [showProviders, setShowProviders] = useState<{ focus?: string } | null>(null);
  const [showStudio, setShowStudio] = useState(false);
  const [showSched, setShowSched] = useState<{ flow?: string; inputs?: Record<string, unknown> } | null>(null);
  const [showLibrary, setShowLibrary] = useState(false);
  const [ccRun, setCcRun] = useState(false);  // the "Run in Claude Code" window
  const [showMove, setShowMove] = useState(false);  // the "Move to Claude Code…" window
  const [runReq, setRunReq] = useState<RunRequest | null>(null);
  const [runNeeds, setRunNeeds] = useState(0);
  const [runState, setRunState] = useState<"idle" | "running" | "gate">("idle");  // gates and approvals that wait in the Run panel
  const [dims, setDims] = useState<Record<string, { width: number; height: number }>>({});
  const [showData, setShowData] = useState<boolean>(() => {
    try { return localStorage.getItem(DATA_LINKS_KEY) !== "0"; } catch { return true; }
  });
  const toggleData = () => setShowData((v) => {
    try { localStorage.setItem(DATA_LINKS_KEY, v ? "0" : "1"); } catch { /* storage not available */ }
    return !v;
  });
  const past = useRef<Doc[]>([]);
  const future = useRef<Doc[]>([]);
  // panel sizes changed with the splitters (this browser); the others follow the CSS defaults
  const [sizes, setSizes] = useState<Partial<PanelSizes>>(loadSizes);
  const resize = (k: keyof PanelSizes) => (px: number | null) => setSizes((s) => {
    const n = { ...s };
    if (px === null) delete n[k]; else n[k] = clampSize(k, px);
    saveSizes(n);
    return n;
  });
  const [menu, setMenu] = useState<MenuState | null>(null);
  const closeMenu = useCallback(() => setMenu(null), []);
  const clip = useRef<Clip | null>(null);
  const kbMenu = useRef(0);
  const runFlowRef = useRef<() => void>(() => undefined);
  const [guideOff, setGuideOff] = useState(0);  // bumps when the guide is hidden or shown again  // time of the last keyboard-opened menu (ignore the browser's own event)

  const dirty = doc !== null && JSON.stringify(doc) !== saved;
  useEffect(() => {
    document.title = `${dirty ? "• " : ""}${current ? `${current} — ` : ""}Agent Flow Studio`;
  }, [dirty, current]);
  // the "saved" note goes as soon as the flow has changes again (it would say saved and not saved);
  // other notes stay (an edit's own note comes with the change)
  const savedNote = useRef<string | null>(null);
  useEffect(() => { if (dirty) setMsg((m) => (m && m.text === savedNote.current ? null : m)); }, [dirty]);
  const flash = useCallback((text: string, bad = false) => {
    setMsg({ text, bad }); setTimeout(() => setMsg(null), bad ? 8000 : 4000);
  }, []);
  const wsActs = useWorkspaceActions(catalog?.workspace, flash);
  /** Another environment: the variables and approvals change, the flows stay. */
  const refreshEnv = () => {
    api.catalog().then(setCatalog).catch(() => undefined);
    if (doc && current && !doc.side) api.validate(current, tidy(doc)).then(setVal).catch(() => undefined);
  };
  /** "Copy to workspace…" works on the saved files: unsaved changes would not go with it. */
  const copyFlow = (how: "copy" | "move" = "copy") => {
    if (!current) return;
    if (dirty) return flash(t("copy.saveFirst"), true);
    wsActs.copyTo({ kind: "flow", name: current }, current, how).then(async (r) => {
      if (!r) return;
      await refreshFlows();  // first: the flow that left must not be opened again
      if (how === "move") { setCurrent(null); setDoc(null); }
    });
  };
  const copyAgent = (id: string, how: "copy" | "move" = "copy") => {
    if (!current) return;
    if (dirty) return flash(t("copy.saveFirst"), true);
    wsActs.copyTo({ kind: "flow_agent", name: current, agent: id }, id, how).then(async (r) => {
      if (!r) return;
      api.library().then(setLibrary);
      if (how === "move") {  // the agent left this flow: load the flow as it is now
        const f = await api.load(current);
        const d = ensureLayout({ spec: f.spec, prompts: f.prompts }, nodeStyle);
        setDoc(d); setSaved(JSON.stringify(d)); setVal(f);
      }
    });
  };

  // ---- load
  // the studio's flows and the workspace's Claude Code flows, in one list
  const refreshFlows = useCallback(() => Promise.all([api.flows(), listCC()]).then(([s, c]) => setFlows(mergeFlows(s, c))), []);
  useEffect(() => {
    api.catalog().then(setCatalog).catch((e) => flash(String(e), true));
    refreshFlows().then(() => undefined);
    api.templates().then(setTemplates).catch(() => undefined);
    api.library().then(setLibrary).catch((e) => flash(String(e), true));
  }, [refreshFlows]);
  // the last open flow (a preference of this browser), else the first one
  useEffect(() => {
    if (current || !flows.length) return;
    const link = parseRunLink(location.hash);  // a link to a run (#flow=…&run=…&step=…) wins
    if (link.flow && flows.some((f) => f.name === link.flow)) {
      setCurrent(link.flow);
      if (link.run) { setRunReq({ mode: "full", open: link.run, flow: link.flow, step: link.step, nonce: Date.now() }); setRight("run"); }
      return;
    }
    let last: string | null = null;
    try { last = localStorage.getItem(LAST_FLOW_KEY); } catch { /* storage not available */ }
    setCurrent(flows.some((f) => f.name === last && !f.clash) ? last : flows[0].name);
  }, [flows, current]);  // eslint-disable-line react-hooks/exhaustive-deps -- setters only
  const currentRef = useRef(current);
  currentRef.current = current;
  /** Shows a flow as read (keep: a reload from the disk keeps the selection and the view). */
  const show = (d: Doc, v: Validation, keep: boolean) => {
    setDoc(d);
    setSaved(JSON.stringify(d));
    setVal(v);
    setSel((s) => (keep ? ccKeepSelection(s, d.spec) : null));
    past.current = [];
    future.current = [];
    if (keep) return;
    setTimeout(() => {
      // the first view, from the flow's own layout (React Flow may still hold the previous flow)
      const el = document.querySelector(".canvas");
      const v = el ? firstView(d.spec, nodeStyle, el.clientWidth, el.clientHeight) : null;
      if (v) rf.setViewport(v); else rf.fitView(FIT);
    }, 50);
  };
  const ccFiles = useCCFiles({ current, dialog, dirty, doc, flash, nodeStyle, refreshFlows, setSaved, t, show });
  const curKind = flows.find((f) => f.name === current && !f.clash)?.kind;  // the same name can change kind (a move)
  useEffect(() => {
    if (!current) return;
    try { localStorage.setItem(LAST_FLOW_KEY, current); } catch { /* storage not available */ }
    const name = current;
    ccFiles.clear();  // at once: until the new flow is read, nothing saves to the old one's files
    if (flows.find((f) => f.name === name && !f.clash)?.kind === "claude-code") {
      ccFiles.open(name).catch((e) => {
        if (currentRef.current === name) { setDoc(null); setSaved(""); }  // never the old flow's doc under this name
        flash(String(e), true);
      });
      return;
    }
    api.load(name).then((r) => {
      if (currentRef.current === name) show(ensureLayout({ spec: r.spec, prompts: r.prompts }, nodeStyle), r, false);
    }).catch((e) => {
      if (currentRef.current === name) setDoc((d) => (d?.side ? null : d));  // a Claude Code doc never stays under a studio name
      flash(String(e), true);
    });
  }, [current, curKind, rf]);  // eslint-disable-line react-hooks/exhaustive-deps -- the flow list of this render

  // ---- validate (debounced) on every change
  useEffect(() => {
    if (!doc || !current) return;
    const t = setTimeout(() => (ccFiles.meta ? ccFiles.validate(current, doc) : api.validate(current, tidy(doc)))
      ?.then(setVal).catch(() => undefined), 400);
    return () => clearTimeout(t);
  }, [doc, current]);  // eslint-disable-line react-hooks/exhaustive-deps -- ccFiles of this render

  // ---- changes with history (none on a read-only Claude Code flow)
  const locked = useRef(false);
  locked.current = !!ccFiles.meta?.readOnly;
  const update = useCallback((fn: (d: Doc) => void, record = true) => {
    if (locked.current) return;
    setDoc((prev) => {
      if (!prev) return prev;
      if (record) { past.current.push(prev); future.current = []; if (past.current.length > 200) past.current.shift(); }
      const next = clone(prev);
      fn(next);
      return next;
    });
  }, []);
  const undo = () => { const p = past.current.pop(); if (p && doc) { future.current.push(doc); setDoc(p); } };
  const redo = () => { const f = future.current.pop(); if (f && doc) { past.current.push(doc); setDoc(f); } };

  const remove = useCallback((s: Selection) => {
    if (!s || !doc) return;
    if (s.kind === "node") {
      if (s.id === doc.spec.start) return flash(t("app.cantDeleteStart"), true);
      update((d) => { ccRemoveStep(d, s.id); removeNode(d.spec, s.id); });
    } else if (s.kind === "data") update((d) => { const i = d.spec.agents[s.agent]?.inputs?.[s.input]; if (i) delete i.from; });
    else update((d) => { ccDropEdges(d, new Set([s.index])); d.spec.edges = (d.spec.edges ?? []).filter((_, i) => i !== s.index); });
    setSel(null);
  }, [doc, update, t]);

  const save = useCallback(async (): Promise<boolean> => {
    if (!doc || !current) return false;
    if (ccFiles.meta) return ccFiles.save();  // a Claude Code flow: its files, over the disk version
    if (doc.side) return false;  // a Claude Code doc still shown while another flow loads: never a studio save
    try {
      let r = await api.save(current, tidy(doc));
      if (r.private_terms?.length) {
        // a public flow (git publishes it) never names private words: keep it on this machine instead?
        if (!(await dialog.confirm({ title: t("loc.privateTitle"), ok: t("loc.privateOk"),
          message: t("loc.privateMessage", { terms: r.private_terms.join(", ") }) }))) return false;
        await api.moveFlow(current, "local");
        await refreshFlows();
        r = await api.save(current, tidy(doc));
      }
      if (!r.saved && !r.blocked_by_secret && r.errors?.length) {
        // half-done flows can be saved: warn, list the first problems and ask
        setTab("problems"); togglePanel("bottom", true);
        const first = r.errors.slice(0, 5).map((e) => `• ${localizeServer(e, e.msg, lang)}`).join("\n");
        const more = r.errors.length > 5 ? `\n${t("app.moreProblems", { n: r.errors.length - 5 })}` : "";
        if (await dialog.confirm({ title: tn("app.saveWithProblemsTitle", r.errors.length),
          message: `${t("app.saveWithProblems")}\n\n${first}${more}`, ok: t("app.saveAnyway") })) {
          r = await api.save(current, tidy(doc), true);
        } else { setVal(r); return false; }
      }
      setVal(r);
      if (r.saved) {
        setSaved(JSON.stringify(doc));
        const note = r.with_problems ? t("app.savedWithProblems", { name: current }) : t("app.savedTo", { name: current });
        savedNote.current = r.with_problems ? null : note;
        flash(note, !!r.with_problems);
        refreshFlows();
        return !r.with_problems;  // saved with problems: a run would fail, so the caller stops
      } else { setTab("problems"); togglePanel("bottom", true); flash(r.blocked_by_secret ? t("app.notSavedSecret") : t("app.notSaved"), true); }
    } catch (e) { flash(String(e), true); }
    return false;
  }, [doc, current, refreshFlows, t, ccFiles.meta]);  // eslint-disable-line react-hooks/exhaustive-deps -- ccFiles.save reads its latest state

  // other parts open the Connectors window with an event (the New flow window, say)
  useEffect(() => {
    const open = () => setShowConns(true);
    const sched = (e: Event) => setShowSched((e as CustomEvent).detail ?? {});
    window.addEventListener("afs:open-connectors", open);
    const board = () => setView("board");
    const studio = () => setShowStudio(true);
    window.addEventListener("afs:open-studio", studio);
    window.addEventListener("afs:open-schedules", sched);
    window.addEventListener("afs:open-board", board);
    return () => { window.removeEventListener("afs:open-connectors", open); window.removeEventListener("afs:open-schedules", sched);
      window.removeEventListener("afs:open-board", board); window.removeEventListener("afs:open-studio", studio); };
  }, []);

  // a short notice when a scheduled run ends (as its schedule's "Tell me" says)
  const [schedAtt] = useScheduleAttention();
  useScheduleNotices(schedAtt, flash);

  // ---- shortcuts (and the browser's "leave page?" warning with unsaved changes)
  useShortcuts({ save, undo, redo, togglePanel, runFlowRef, sel, menu, clip, dirty,
    copyNode: (n) => copyNode(n), pasteNode: () => pasteNode(), duplicateNode: (n) => duplicateNode(n), renameDialog: (n) => renameDialog(n) });

  // what the parts in appParts/ use (see EditorCtx); later actions join it as they are made
  // the server's check plus one of the editor's own: a step still holding the placeholder prompt
  const shownVal = useMemo(() => withPlaceholderWarnings(val, doc, (agent) => t("warn.placeholderPrompt", { agent })), [val, doc, t]);
  const ctx = { catalog, cc: ccFiles.cc, clip, copyAgent, current, dialog, dims, dirty, doc, flash, flows, kbMenu, library, nodeStyle, refreshFlows, remove, rf, sel, setCurrent, setDoc, setLibrary, setMenu, setRight, setRunReq, setSaved, setSel, setView, showData, t, templates, trace, update, val: shownVal };
  const { nodes, edges } = useCanvasGraph(ctx);
  const { onNodesChange, onEdgesChange, onDelete, isValidConnection, onConnect } = useCanvasHandlers({
    doc, update, setSel, setDims, nodeStyle, flash, t, showData });

  // ---- palette
  const addNode = (kind: PaletteKind, at?: { x: number; y: number }) => {
    if (!doc) return;
    const id = uniqueName(doc.spec, PALETTE.find((p) => p.kind === kind)!.base);
    // a click: under the selected step (the view follows it), linked so it never starts unreachable
    const spot = at ? null : freeSpot(doc.spec, sel?.kind === "node" ? sel.id : null, nodeStyle);
    const p = at ?? spot ?? rf.screenToFlowPosition({ x: window.innerWidth / 2 - 120, y: window.innerHeight / 2 - 50 });
    if (spot) setTimeout(() => rf.setCenter(spot.x + spot.w / 2, spot.y + 60, { zoom: rf.getZoom(), duration: 250 }), 30);
    update((d) => {
      if (kind === "agent") d.spec.agents[id] = newAgent(t("default.agentDescription"), t("default.agentPrompt"));
      // an action node: a connector action run by the studio (no prompt, no model)
      else if (kind === "action") d.spec.agents[id] = { description: t("default.actionDescription"),
        action: { connector: Object.keys(catalog?.connections ?? {})[0] ?? "", name: "" }, outputs: {} };
      // a subflow node: another flow of this workspace as one step (graph mode)
      else if (kind === "subflow") {
        d.spec.agents[id] = { description: t("default.subflowDescription"),
          subflow: { flow: flows.find((f) => f.name !== current)?.name ?? "", inputs: {}, outputs: {} }, outputs: {} };
        if (d.spec.execution !== "graph") flash(t("app.subflowNeedsGraph"));
      }
      else d.spec.gates = { ...d.spec.gates, [id]: newGate(kind, t(`node.${kind}`)) };
      d.spec.layout = { ...d.spec.layout, [id]: { x: Math.round(p.x), y: Math.round(p.y) } };
      linkAfter(d.spec, kind, id, spot?.anchor, t("node.approved"));
      if (d.side) ccNewStep(d, id, ccFiles.cc?.agents ?? [], [], ccFiles.cc?.files);  // a Claude Code step: its side, a new agent file
    });
    setSel({ kind: "node", id });
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    const at = rf.screenToFlowPosition({ x: e.clientX - 120, y: e.clientY - 40 });
    const kind = e.dataTransfer.getData("application/x-flow-node") as PaletteKind;
    if (kind) addNode(kind, at);
    const lib = library.find((l) => l.id === e.dataTransfer.getData("application/x-flow-library"));
    if (lib) insertLibrary(lib, at);
  };

  const { showProps, requestRun, copyNode, pasteNode, duplicateNode, modelGrid, renameDialog, addPort } = useNodeActions(ctx);
  const { insertLibrary, updateFromLibrary, detachFromLibrary, saveToLibrary, libState } = useLibraryActions({ ...ctx, showProps });
  // the step links' handles move (top/bottom or sides) with the flow's arrange: React Flow measures
  // the handles again, or the links would still point at the old places
  const arrangeMode = doc?.spec.arrange ?? "vertical";
  const arrangeNow = t("app.arrangeAs", { how: t(`arrange.${arrangeMode}`) });
  const remeasure = useUpdateNodeInternals();
  useEffect(() => { remeasure(nodes.map((n) => n.id)); }, [arrangeMode]); // eslint-disable-line react-hooks/exhaustive-deps -- only when it changes
  const { menuAt, nodeMenu, edgeMenu, paneMenu, arrange, arrangeMenu, fromKeyboard, onCanvasKey } = useCanvasMenus({ ...ctx, addNode, addPort, copyNode, detachFromLibrary, duplicateNode, libState, modelGrid, pasteNode, renameDialog, requestRun, saveToLibrary, showProps, updateFromLibrary });
  const { confirmDiscard, switchFlow, createFlow, deleteFlow, moveFlow, newFlowWindow, assistGoal, clearGoal } = useFlowFiles(ctx);
  // "Ask the assistant" on a failed run: the chat opens and sends the question with the run
  const [askRun, setAskRun] = useState<{ flow: string; text: string; run: RunRef; nonce: number } | null>(null);
  if (!catalog) return <div className="loading">{t("app.loading")}</div>;
  const currentFlow = flows.find((f) => f.name === current);
  const errors = shownVal?.errors ?? [];
  const warnings = shownVal?.warnings ?? [];
  // windows over the page: in the flow editor and in the Board alike
  const windows = <>
    {showLibrary && <LibraryManager library={library} locations={catalog.locations ?? ["local"]}
        onChange={async () => setLibrary(await api.library())} onClose={() => setShowLibrary(false)} />}
    {showConns && <Connections onClose={() => {
        setShowConns(false);
        api.catalog().then(setCatalog).catch(() => undefined);
        if (doc && current && !doc.side) api.validate(current, tidy(doc)).then(setVal).catch(() => undefined);
      }} />}
    {showProviders && <Providers focus={showProviders.focus ?? null} onClose={() => {
        setShowProviders(null);
        api.catalog().then(setCatalog).catch(() => undefined);
        if (doc && current && !doc.side) api.validate(current, tidy(doc)).then(setVal).catch(() => undefined);
      }} />}
    {showStudio && <StudioWindow flash={flash} onClose={() => {
        setShowStudio(false);
        api.catalog().then(setCatalog).catch(() => undefined);  // "(from the studio)" labels
      }} />}
    {showSched && <Schedules flow={showSched.flow} prefill={showSched.inputs} onClose={() => setShowSched(null)}
      onOpenFlow={async (name) => {
        setShowSched(null);
        if (name !== current && !(await confirmDiscard())) return;
        setCurrent(name); setView("flow"); setSel(null); setRight("props");
        setTimeout(() => {  // the Writing part of Flow properties, at its autonomy
          const el = document.getElementById("flow-autonomy");
          reveal(el, "center"); el?.focus();
        }, 300);
      }} />}
    {showMove && current && <MoveToCC flow={current} roots={catalog?.workspace?.roots ?? []} onClose={() => setShowMove(false)}
      onMoved={async (name) => {
        setShowMove(false);
        await refreshFlows();  // first: the studio flow now hides, the Claude Code flow is listed
        // the new flow can carry the studio flow's name: the load effect keys on the kind too
        if (/[#&]run=/.test(location.hash)) history.replaceState(null, "", location.pathname + location.search);  // no studio run request for it
        setView("flow"); setSel(null); flash(t("ccmove.moved", { name }));
      }} />}
    {ccRun && ccFiles.cc && <CCRunWindow name={ccFiles.cc.name} inputs={ccFiles.cc.side.inputs} onClose={() => setCcRun(false)} />}
  </>;
  const isCC = !!(ccFiles.meta || doc?.side);  // a Claude Code flow: no Run panel, no flow assistant
  const tabNow = isCC ? "props" : right;
  const board = view === "board" && !!catalog.workspace;
  const envKind = catalog.workspace && (catalog.workspace.environments?.length ?? 0) > 0 ? catalog.workspace.kind ?? "dev" : null;
  const statusKind = !val ? "pending" : !val.ok ? "bad" : warnings.length ? "warn" : "ok";
  const runShown = runNeeds > 0 || runState === "gate" ? "gate" : runState;
  const runFlow = () => {
    if (runShown === "idle") {
      setRunReq({ mode: "full", nonce: Date.now() });
      let tries = 0;  // the form appears a moment later: focus its first input once it is there
      const focusFirst = () => {
        const el = document.querySelector<HTMLElement>(
          "#rp-view-setup fieldset :is(input:not([type=hidden]), textarea, select)");  // the flow's inputs
        if (el && document.activeElement !== el) el.focus();
        if ((!el || document.activeElement !== el) && ++tries < 12) setTimeout(focusFirst, 80);
      };
      setTimeout(focusFirst, 60);
    }
    setRight("run");
  };
  const ccPath = ccFiles.meta?.skillPath;
  const moveRoots = catalog.workspace?.roots ?? [];
  const moveReason = moveRoots.length === 0 ? t("ccmove.noRoots") : dirty ? t("ccmove.saveFirst") : t("ccmove.menuTitle");
  const flowMenu = (x: number, y: number) => setMenu(ccPath ? { x, y, title: current ?? "", items: [
    { label: t("cc.copyPath"), title: ccPath, onSelect: () => { navigator.clipboard?.writeText(ccPath).then(() => flash(t("cc.pathCopied"))).catch(() => flash(ccPath)); } },
  ] } : { x, y, title: current ?? "", items: [
    ...(currentFlow ? [{ label: t("loc.menuItem", { place: currentFlow.public ? t("loc.public") : locLabel(t, currentFlow.location ?? "local") }), onSelect: moveFlow },
      { kind: "sep" as const }] : []),
    ...(current && guideHidden(current) ? [{ label: t("guide.showAgain"), onSelect: () => { setGuideHidden(current, false); setGuideOff((n) => n + 1); } }] : []),
    { label: t("sched.edit"), onSelect: () => current && openSchedules({ flow: current }) },
    { kind: "sep" as const },
    { label: t("app.duplicate"), onSelect: () => current && createFlow(current) },
    { label: t("copy.button"), title: t("copy.flowTitle"), onSelect: () => copyFlow("copy") },
    { label: t("copy.moveButton"), title: t("copy.moveFlowTitle"), onSelect: () => copyFlow("move") },
    { label: t("loc.moveMenu"), title: t("loc.moveTitle"), onSelect: moveFlow },
    { label: t("ccmove.menu"), title: moveReason, disabled: moveRoots.length === 0 || dirty, onSelect: () => setShowMove(true) },
    { kind: "sep" },
    { label: t("app.deleteFlow"), danger: true, onSelect: deleteFlow },
  ] });
  runFlowRef.current = isCC ? () => setCcRun(true) : runFlow;
  const header = (
    <header className={`topbar${envKind ? ` env-${envKind}` : ""}`}>
      <div className="tb-zone">
        <WorkspaceBar current={catalog.workspace} beforeSwitch={confirmDiscard} onEnv={refreshEnv} flash={flash} />
        <span className="sep" />
        <span className="tb-seg" role="group" aria-label={t("board.viewLabel")}>
          <button className={view === "board" ? "on" : ""} aria-pressed={view === "board"} title={t("board.toggleTitle")}
            onClick={() => setView("board")}>{t("board.toBoard")}</button>
          <button className={view !== "board" ? "on" : ""} aria-pressed={view !== "board"} onClick={() => setView("flow")}>{t("board.toFlow")}</button>
        </span>
        {!board && <>
          <span className="sep" />
          <span className="tb-flow">
            {dirty && <span className="dirty-dot" aria-hidden="true" title={t("app.unsaved")} />}
            <select id="flow-select" value={current ?? ""} aria-label={t("app.flowLabel")} aria-describedby={dirty ? "flow-dirty" : undefined}
              onChange={(e) => switchFlow(e.target.value)}>
              {flows.map((f) => <option key={`${f.kind}:${f.name}`} value={f.clash ? "" : f.name} disabled={f.clash}
                title={f.clash ? t("cc.clashTitle", { name: f.name }) : f.name}>{f.title}{f.valid ? "" : " ⚠"}
                {f.kind === "claude-code" ? ` · ${t("cc.tag")}` : ""}
                {f.public ? ` · ${t("loc.public")}` : f.location && f.location !== "local" && f.location !== "workspace" ? ` · ${f.location}` : ""}</option>)}
            </select>
            {dirty && <span id="flow-dirty" className="sr-only">{t("app.unsaved")}</span>}
          </span>
          <button className="tb-flowmenu" aria-label={t("app.flowActions")} title={t("app.flowActions")} aria-haspopup="menu" disabled={!current}
            onClick={(e) => { const r = (e.currentTarget as HTMLElement).getBoundingClientRect(); flowMenu(r.left, r.bottom + 2); }}>
            <span className="tb-flowmenu-text" aria-hidden="true">{t("app.flowMenu")} </span>▾</button>
          {currentFlow && !ccFiles.meta && <button className="tb-loc" title={t("loc.moveTitle")} onClick={moveFlow}
            aria-label={t("loc.chipLabel", { place: currentFlow.public ? t("loc.public") : locLabel(t, currentFlow.location ?? "local") })}>
            <LocationBadge loc={currentFlow.location} isPublic={currentFlow.public} /></button>}
          <button className={`tb-status ${statusKind}`} data-status={statusKind} onClick={() => { setTab("problems"); togglePanel("bottom", true); }}>
            {statusKind === "bad" ? <>✕ {tn("app.problems", errors.length)}</>
              : statusKind === "warn" ? <>⚠ {tn("app.warnings", warnings.length)}</>
              : statusKind === "pending" ? t("app.checking") : t("app.valid")}
          </button>
        </>}
      </div>
      <span className="grow" />
      <div className="tb-zone tb-work">
        <button onClick={() => createFlow()}>{t("app.new")}</button>
        {!board && <>
          <span className="sep" />
          <span className="tb-history" role="group" aria-label={t("app.history")}>
            <button onClick={undo} disabled={!past.current.length} aria-label={t("app.undo")} title={t("app.undoTitle")}
              aria-keyshortcuts="Control+Z"><Icon id="undo" size={16} /></button>
            <button onClick={redo} disabled={!future.current.length} aria-label={t("app.redo")} title={t("app.redoTitle")}
              aria-keyshortcuts="Control+Y Control+Shift+Z"><Icon id="redo" size={16} /></button>
          </span>
          {dirty
            ? <button className="primary tb-save" onClick={save} aria-keyshortcuts="Control+S" title={t("app.saveTitle")}>
                {t("app.save")}<kbd aria-hidden="true">Ctrl+S</kbd></button>
            : <button className="tb-saved" aria-disabled="true" title={t("app.allSaved")} onClick={() => undefined}>✓ {t("app.saved")}</button>}
          {isCC
            ? <button className="tb-run btn-run idle" onClick={() => setCcRun(true)} aria-keyshortcuts="Control+Enter" title={t("cc.runButtonTitle")}
                aria-label={t("cc.runButton")}><span aria-hidden="true">▶</span>
                <span className="tb-run-long" aria-hidden="true">{t("cc.runButton")}</span><span className="tb-run-short" aria-hidden="true">{t("cc.tag")}</span></button>
            : <button className={`tb-run btn-run ${runShown}${envKind === "prod" ? " prod" : ""}`} onClick={runFlow} aria-keyshortcuts="Control+Enter"
                aria-label={runShown === "running" ? t("app.runningLabel") : runShown === "gate" ? t("app.needsYouLabel") : envKind === "prod" ? t("app.runFlowProd") : t("app.runFlow")}
                title={runShown === "idle" ? t("app.runFlowTitle") : t("app.openRun")}>
                <span aria-hidden="true">{runShown === "running" ? "●" : runShown === "gate" ? "?" : "▶"}</span>
                {runShown === "running" ? t("app.running") : runShown === "gate" ? t("app.needsYou") : envKind === "prod" ? t("app.runFlowProd") : t("app.runFlow")}</button>}
        </>}
        <button className="tb-connmenu" aria-haspopup="menu" aria-label={t("app.connections")} title={t("app.connectionsTitle")}
          onClick={(e) => { const r = (e.currentTarget as HTMLElement).getBoundingClientRect(); setMenu({ x: r.right - 180, y: r.bottom + 2, title: t("app.connections"), items: [
            { label: `${t("app.connectors")}…`, onSelect: () => setShowConns(true) },
            { label: `${t("app.providers")}…`, onSelect: () => setShowProviders({}) },
          ] }); }}>{t("app.connections")} ▾</button>
        <button className="tb-conn" onClick={() => setShowConns(true)} aria-label={t("app.connectors")} title={t("app.connectors")}>
          <Icon id="database" size={16} /><span className="tb-conn-text" aria-hidden="true">{t("app.connectors")}</span></button>
        <button className="tb-conn" onClick={() => setShowProviders({})} aria-label={t("app.providers")} title={t("app.providersTitle")}>
          <Icon id="cloud" size={16} /><span className="tb-conn-text" aria-hidden="true">{t("app.providers")}</span></button>
        <Prefs theme={theme} setTheme={setTheme} nodeStyle={nodeStyle} setNodeStyle={setNodeStyle}
          panels={board ? null : hidden} togglePanel={togglePanel} />
      </div>
      <div className="sr-only" role="status" aria-live="polite">{msg?.text ?? ""}</div>
      {msg && <span className={`msg tb-toast${msg.bad ? " bad" : ""}`} aria-hidden="true">{msg.text}</span>}
    </header>
  );
  if (view === "board" && catalog.workspace) return (
    <EnvKindContext.Provider value={envKind}>
    <div className={`app board-mode${hidden.insp ? " hide-insp" : ""}`}>
      {header}
      <Board ws={catalog.workspace} flash={flash} onSaved={refreshEnv}
        onConnectors={() => setShowConns(true)}
        onCatalog={() => { api.catalog().then(setCatalog).catch(() => undefined); }}
        side={sizes.insp ?? (window.innerWidth < 1320 ? 320 : DEFAULT_SIZES.insp)} onSide={resize("insp")}
        flowsKey={flows.map((f) => f.name).join(",")} onFlowsChanged={refreshFlows} onNewFlow={() => createFlow()}
        onDuplicate={(name, title) => createFlow(name, title)}
        onOpenRun={async (name, input) => {  // a run that waits for the person: open it in the Run panel
          if (name !== current && !(await confirmDiscard())) return;
          setCurrent(name); setView("flow"); setRunReq({ mode: "full", open: input, flow: name, nonce: Date.now() }); setRight("run");
        }}
        onOpen={async (name) => { if (name === current || (await confirmDiscard())) { setCurrent(name); setView("flow"); } }}
        onRun={async (name) => {
          if (name !== current && !(await confirmDiscard())) return;
          setCurrent(name); setView("flow"); setRight("run");
        }}
        onFix={async (name) => {  // a flow that does not load: open it with its problems in view
          if (name !== current && !(await confirmDiscard())) return;
          setCurrent(name); setView("flow"); setTab("problems"); togglePanel("bottom", true);
        }} />
      {windows}
      {newFlowWindow}
      {ccFiles.conflictWindow}
    </div>
    </EnvKindContext.Provider>
  );
  return (
    <EnvKindContext.Provider value={envKind}>
    <div className={`app${hidden.pal ? " hide-pal" : ""}${hidden.insp ? " hide-insp" : ""}${hidden.bottom ? " hide-bottom" : ""}`} style={{
      ...(sizes.pal ? { "--pal-w": `${sizes.pal}px` } : {}),
      ...(sizes.insp ? { "--insp-w": `${sizes.insp}px` } : {}),
      ...(sizes.bottom ? { "--bottom-h": `${sizes.bottom}px` } : {}),
    } as CSSProperties}>
      {header}

      <Palette cc={isCC} catalog={catalog} library={library} addNode={(k) => addNode(k)} insertLibrary={(l) => insertLibrary(l)}
        // the window opens on the loaded list: an empty one would open it on the assistant
        manage={() => api.library().then((l) => { setLibrary(l); setShowLibrary(true); })
          .catch((e) => flash(String(e), true))} />

      <main className={`canvas${assistBusy ? " busy" : ""}`} onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = "move"; }} onDrop={onDrop}
        onKeyDown={onCanvasKey}>
        {doc && (
          <ArrangeCtx.Provider value={arrangeMode}>
          <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} colorMode={base}
            onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} onConnect={onConnect} onDelete={onDelete}
            isValidConnection={isValidConnection} nodesDraggable={!ccFiles.meta?.readOnly} nodesConnectable={!ccFiles.meta?.readOnly}
            onNodeContextMenu={(e, n) => {
              e.preventDefault();
              if (fromKeyboard() || n.id === CONTEXT_NODE || n.id === INPUTS_NODE) return;
              const p = menuAt(e, e.currentTarget as Element); nodeMenu(n.id, p.x, p.y);
            }}
            onEdgeContextMenu={(e, ed) => {
              e.preventDefault();
              if (fromKeyboard()) return;
              const p = menuAt(e, e.currentTarget as Element); edgeMenu(ed.id, p.x, p.y);
            }}
            onPaneContextMenu={(e) => {
              e.preventDefault();
              if (fromKeyboard()) return;
              const p = menuAt(e); paneMenu(p.x, p.y);
            }}
            onBeforeDelete={async ({ nodes: ns, edges: es }) => ({ nodes: ns.filter((n) => n.id !== doc.spec.start), edges: es })}
            onNodeDragStart={() => { if (doc) { past.current.push(doc); future.current = []; } }}
            onPaneClick={() => setSel(null)} deleteKeyCode={ccFiles.meta?.readOnly ? null : ["Delete", "Backspace"]}
            minZoom={0.2} maxZoom={2} proOptions={{ hideAttribution: true }}>
            <Background gap={20} />
            <Controls />
            <MiniMap pannable zoomable style={{ width: 160, height: 110 }} />
          </ReactFlow>
          </ArrangeCtx.Provider>
        )}
        {doc && current && !isCC && !guideHidden(current) && guideOff >= 0 && (
          <BuildGuide flow={current} doc={doc} val={val} dirty={dirty} runKey={`${runState}:${guideOff}`}
            onSelect={(n) => { setSel({ kind: "node", id: n }); setRight("props"); }}
            onField={(n, field) => {  // the node's properties, at the field the step is about
              setSel({ kind: "node", id: n }); setRight("props"); togglePanel("insp", true);
              setTimeout(() => {
                const body = document.querySelector<HTMLElement>("aside.right .right-body:not([hidden])");
                const at = field === "action" ? body?.querySelector<HTMLElement>("select")
                  : body?.querySelector<HTMLElement>(`[data-guide="${field}"]`);
                reveal(at);  // its section opens
                document.scrollingElement?.scrollTo(0, 0);  // only the panel scrolls, never the page
                (at?.matches("select") ? at : at?.querySelector<HTMLElement>("textarea")
                  ?? at?.querySelector<HTMLElement>("input, select, button"))?.focus();
              }, 80);
            }}
            onSave={() => { save(); }} onRun={() => runFlowRef.current()}
            onPassData={(agent, ref) => {  // an input of the next step, from the step before it
              const out = ref.slice(ref.indexOf(".") + 1);
              update((d) => { const a = d.spec.agents[agent]; a.inputs = { ...a.inputs, [out]: { from: ref } }; });
              setSel({ kind: "node", id: agent }); setRight("props");
            }}
            onHide={() => { setGuideHidden(current, true); setGuideOff((n) => n + 1); }} />)}
        {doc && <div className="canvas-tools" role="toolbar" aria-label={t("app.canvasTools")}>
          <span className="arrange-split" role="group" aria-label={t("app.arrange")}>
            <button onClick={() => arrange()} aria-label={arrangeNow} title={arrangeNow}>
              {t("app.arrange")} <span className="arrange-icon" aria-hidden="true">{ARRANGE_ICON[arrangeMode]}</span></button>
            <button className="arrange-more" aria-haspopup="menu" aria-expanded={menu?.title === t("app.arrangeHow")}
              aria-label={t("app.arrangeHow")} title={t("app.arrangeHow")}
              onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); arrangeMenu(r.left, r.bottom + 4); }}>▾</button>
          </span>
          {!isCC && <button className={showData ? "on" : ""} aria-pressed={showData} onClick={toggleData}
            title={t("app.dataLinksTitle")}>{t("app.dataLinks")}</button>}
        </div>}
        {ccFiles.readOnlyReason !== null && <div className="cc-readonly" role="status">
          <strong>{t("cc.readOnlyTitle")}</strong> {t("cc.readOnly")}{ccFiles.readOnlyReason && <> <span className="cc-reason">{ccFiles.readOnlyReason}</span></>}</div>}
        {menu && <ContextMenu menu={menu} onClose={closeMenu} />}
      </main>

      <aside className="right">
        <div className="right-tabs">
          <button className={tabNow === "props" ? "on" : ""} onClick={() => setRight("props")}>{t("tabs.properties")}</button>
          {!isCC && <><button className={right === "chat" ? "on" : ""} onClick={() => setRight("chat")}>
            {t("tabs.assistant")}{assistBusy ? " ●" : ""}</button>
          <button className={right === "run" ? "on" : ""} onClick={() => setRight("run")}
            title={runNeeds ? t("rp.needsYouBody", { n: String(runNeeds) }) : undefined}>
            {t("tabs.run")}{runNeeds > 0 && <span className="rp-count" aria-label={t("rp.needsYouBody", { n: String(runNeeds) })}>{runNeeds}</span>}</button></>}
        </div>
        {doc && <div className="right-body" hidden={tabNow !== "props"}>
          <Inspector doc={doc} sel={sel} catalog={catalog} val={val} update={update} select={setSel} remove={remove}
            flows={flows.map((f) => f.name)} cc={ccFiles.cc} dirty={dirty} ccReload={ccFiles.reload}
            openProviders={(focus) => setShowProviders({ focus })}
            library={{ state: libState, update: updateFromLibrary, detach: detachFromLibrary, save: saveToLibrary,
              has: (lib) => library.some((l) => l.id === lib) }}
            testAgent={(id) => {
              const until = id.startsWith("until:");
              setRunReq({ mode: until ? "until" : "agent", target: until ? id.slice(6) : id, nonce: Date.now() });
              setRight("run");
            }} />
        </div>}
        {doc && current && !isCC && <div className="right-body" hidden={right !== "chat"}>
          <Chat key={current} flow={current} lang={lang} doc={doc} onBusy={setAssistBusy}
            first={assistGoal?.flow === current ? assistGoal : null} onFirstSent={clearGoal}
            ask={askRun?.flow === current ? askRun : null} onAskSent={() => setAskRun(null)}
            onLibrary={() => api.library().then(setLibrary).catch((e) => flash(String(e), true))} apply={(d) => {
            const n = ensureLayout(d, nodeStyle);
            update((x) => { x.spec = n.spec; x.prompts = n.prompts; });
          }} />
        </div>}
        {doc && current && !isCC && <div className="right-body" hidden={right !== "run"}>
          <RunPanel key={current} flow={current} doc={doc} dirty={dirty} mock={catalog.mock} onTrace={setTrace} request={runReq}
            focus={sel?.kind === "node" ? sel.id : null} onFocusNode={(id) => setSel({ kind: "node", id })} onAttention={setRunNeeds}
            onRunState={setRunState} onSave={save} problems={errors.length}
            onAskAssistant={(run) => {
              setAskRun({ flow: current, run, nonce: Date.now(),
                text: run.step ? t("rp.askStepMessage", { step: run.step }) : t("rp.askMessage") });
              setRight("chat");
            }}
            onProblems={() => { setTab("problems"); togglePanel("bottom", true); }}
            onRetrySetting={() => {  // the retry card's link: Properties of the flow, at its Retry field
              setSel(null); setRight("props");
              setTimeout(() => {
                const el = document.getElementById("flow-retry");
                reveal(el, "center");  // its section opens first
                el?.querySelector<HTMLElement>("input")?.focus();
              }, 60);
            }}
            onOpenRun={async (f, input) => {  // a run of another flow that waits: switch to that flow, then open it
              if (f !== current && !(await confirmDiscard())) return;
              setCurrent(f); setRunReq({ mode: "full", open: input, flow: f, nonce: Date.now() }); setRight("run");
            }} />
        </div>}
      </aside>

      <footer className={`bottom${hidden.bottom && errors.length ? " has-bad" : hidden.bottom && warnings.length ? " has-warn" : ""}`}>
        <div className="tabs">
          <button className={tab === "problems" && !hidden.bottom ? "on" : ""} onClick={() => { setTab("problems"); togglePanel("bottom", true); }}>
            {t("bottom.problemsTab")}
            {errors.length > 0 && <span className="cnt bad" aria-label={tn("app.problems", errors.length)}>✕ {errors.length}</span>}
            {warnings.length > 0 && <span className="cnt warn" aria-label={tn("app.warnings", warnings.length)}>⚠ {warnings.length}</span>}</button>
          {doc?.spec.execution !== "graph" && <button className={tab === "flow" && !hidden.bottom ? "on" : ""} onClick={() => { setTab("flow"); togglePanel("bottom", true); }}>{t("bottom.flow")}</button>}
          {val?.allowed_tools && <span className="muted small" title={t("bottom.allowedToolsTitle")}>{tn("bottom.allowedTools", val.allowed_tools.length)}</span>}
          <span className="grow" />
          <button className="icon-btn bottom-toggle" aria-expanded={!hidden.bottom} aria-keyshortcuts="Control+J"
            aria-label={hidden.bottom ? t("bottom.open") : t("bottom.close")} title={`${hidden.bottom ? t("bottom.open") : t("bottom.close")} (Ctrl+J)`}
            onClick={() => togglePanel("bottom")}>{hidden.bottom ? "▴" : "▾"}</button>
        </div>
        <div className="tab-body">
          {tab === "problems" && (errors.length === 0 && warnings.length === 0
            ? <p className="muted">{t("bottom.noProblems")} <code>agent-flow-studio-flows validate</code>.</p>
            : <ul className="problems">
              {errors.map((e, i) => (
                <li key={i} onClick={() => e.nodes[0] && setSel({ kind: "node", id: e.nodes[0] })} className={e.nodes.length ? "link" : ""}>
                  {e.loc && <code>{e.loc}</code>} {localizeServer(e, e.msg, lang)}
                </li>))}
              {warnings.map((e, i) => (
                <li key={`w${i}`} className="warn-text">
                  ⚠ {e.loc && <code>{e.loc}</code>} {localizeServer(e, e.msg, lang)}
                </li>))}
            </ul>)}
          {tab === "flow" && doc?.spec.execution !== "graph" && <pre className="mono">{val?.flow_section ?? t("bottom.flowPending")}</pre>}
        </div>
      </footer>
      <div className="split-host split-pal">
        <Splitter edge="right" size={sizes.pal ?? DEFAULT_SIZES.pal} onSize={resize("pal")} label={t("app.resizePanel")} />
      </div>
      <div className="split-host split-insp">
        <Splitter edge="left" size={sizes.insp ?? DEFAULT_SIZES.insp} onSize={resize("insp")} label={t("app.resizePanel")} />
      </div>
      <div className="split-host split-bottom">
        <Splitter edge="top" size={sizes.bottom ?? DEFAULT_SIZES.bottom} onSize={resize("bottom")} label={t("app.resizePanel")} />
      </div>
      {windows}
      {newFlowWindow}
      {ccFiles.conflictWindow}

    </div>
    </EnvKindContext.Provider>
  );
}

export default function App() {
  return <ReactFlowProvider><Editor /></ReactFlowProvider>;
}
