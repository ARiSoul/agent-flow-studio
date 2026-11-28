// The Connectors window: the list (name, type, environment, state), one "+ New connector…" with
// a type picker, and the selected connector with what people do most first (secret, sign-in,
// Test connection) and the rare settings in folded sections (remembered per type). The shared
// Modal shell asks before unsaved edits are lost (Escape, backdrop, ×, another connector).
import { useEffect, useState } from "react";
import { errorText } from "./api";
import { useDialog } from "./Dialog";
import { LANGS, useI18n } from "./i18n";
import { localizeServer } from "./i18n/server";
import { locLabel } from "./LibraryManager";
import { Modal, useModalGuard } from "./Modal";
import { MoreMenu } from "./RunParts";
import { shortPath } from "./Workspaces";
import { useWorkspaceActions } from "./Workspaces";
import { AuthFields } from "./connParts/AuthFields";
import { Section } from "./connParts/Section";
import { API_ACTIONS_EXAMPLE, blank, freeActionName, req, SLUG, stepLine, typeGroup, WEB_ACTIONS_EXAMPLE,
  type Auth, type Conn, type Meta, type Recorded } from "./connParts/model";


export function Connections({ onClose }: { onClose: () => void }) {
  const { t, tOr, lang } = useI18n();
  const dialog = useDialog();
  const [meta, setMeta] = useState<Meta | null>(null);
  const [sel, setSel] = useState<string | null>(null); // name, or "" for a new one
  const [name, setName] = useState("");
  const [form, setForm] = useState<Conn | null>(null);
  const [secret, setSecret] = useState("");
  const [envVar, setEnvVar] = useState("");
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  const acts = useWorkspaceActions(undefined, (text, bad) => setMsg({ text, bad }));
  const [busy, setBusy] = useState(false);
  const [rec, setRec] = useState<Recorded | null>(null);
  const [fixed, setFixed] = useState<Set<string>>(new Set());  // typed fields kept as fixed values
  const [tested, setTested] = useState<{ action: string; ok: boolean; text: string; blocked?: string[];
    params: Record<string, string>; ts?: number } | null>(null);
  // the last test of each action of the selected connector (kept on this machine)
  const [lastTests, setLastTests] = useState<Record<string, { ok: boolean; result?: unknown; error?: string;
    blocked?: string[]; params?: Record<string, string>; ts: number }>>({});
  useEffect(() => {
    setTested(null);
    if (!sel) { setLastTests({}); return; }
    fetch(`/api/connections/${sel}/tests`).then((r) => (r.ok ? r.json() : { tests: {} }))
      .then((d) => setLastTests(d.tests ?? {})).catch(() => setLastTests({}));
  }, [sel]);
  const showTest = (action: string, x: (typeof lastTests)[string]) => setTested({
    action, ok: x.ok, text: x.ok ? JSON.stringify(x.result, null, 2) : String(x.error),
    blocked: x.blocked, params: x.params ?? {}, ts: x.ts });
  const [allowPost, setAllowPost] = useState(false);  // the recorded draft lets the page POST
  const [picking, setPicking] = useState(false);  // the type picker of a new connector
  const [testOut, setTestOut] = useState<{ ok: boolean; text: string } | null>(null);
  const [base, setBase] = useState("null");  // the form as saved (unsaved edits differ)
  const dirty = form !== null && (sel === "" || JSON.stringify(form) !== base);
  const guard = useModalGuard(dirty);

  const reload = async (pick?: string | null) => {
    const r = await fetch("/api/connections");
    const m = (await r.json()) as Meta;
    setMeta(m);
    const p = pick === undefined ? sel : pick;
    if (p && m.connections[p]) { setSel(p); setName(p); setForm(structuredClone(m.connections[p])); setBase(JSON.stringify(m.connections[p])); }
  };
  useEffect(() => { reload().catch((e) => setMsg({ text: String(e), bad: true })); }, []); // eslint-disable-line
  // back from the provider's sign-in tab: refresh only the sign-in state (keeps unsaved edits)
  useEffect(() => {
    const onFocus = () => {
      fetch("/api/connections").then((r) => r.json()).then((m: Meta) => setMeta((old) => old && {
        ...old, connections: Object.fromEntries(Object.entries(old.connections).map(([n, c]) =>
          [n, { ...c, oauth: m.connections[n]?.oauth ?? c.oauth }])),
      })).catch(() => undefined);
    };
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, []);

  // while a recording window is open, read the steps it has so far
  useEffect(() => {
    if (!rec?.recording) return;
    const id = window.setInterval(() => {
      fetch(`/api/connections/${rec.name}/browser/record`).then((r) => (r.ok ? r.json() : null))
        .then((d: Omit<Recorded, "name"> | null) => d && setRec((old) => old && old.name === rec.name ? { ...d, name: rec.name } : old))
        .catch(() => undefined);
    }, 1500);
    return () => window.clearInterval(id);
  }, [rec?.recording, rec?.name]);

  if (!meta) return <Modal title={t("conn.title")} onClose={onClose}><p className="muted pad">{t("conn.loading")}</p></Modal>;
  const isNew = sel === "";
  const set = (p: Partial<Conn>) => setForm((f) => (f ? { ...f, ...p } : f));
  const setAuth = (p: Partial<Auth>) => setForm((f) => (f ? { ...f, auth: { ...f.auth, ...p } } : f));
  const tp = form ? meta.types[form.type] : null;
  const m = form ? meta.methods[form.auth.method] : null;
  const saved = !isNew && sel ? meta.connections[sel] : undefined;
  const savedSecret = saved?.secret;
  const signIn = saved?.oauth ?? null;
  const method = form?.auth.method;
  const fmtDate = (s: number) => new Date(s * 1000).toLocaleString(LANGS[lang].html);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true); setMsg(null);
    try { await fn(); } catch (e) { setMsg({ text: errorText(e, t), bad: true }); }
    finally { setBusy(false); }
  };
  const save = () => run(async () => {
    if (!form) return;
    if (!SLUG.test(name)) throw new Error(t("conn.slugError"));
    if (isNew && meta.connections[name]) throw new Error(t("conn.exists"));
    // the actions go as YAML text (the server parses and checks them)
    const body = { ...form, secrets: undefined, secret: undefined, oauth: undefined, actions: undefined,
      web_session: undefined, actions_yaml: form.actions_yaml ?? "",
      // a new connector goes where the field says (the open workspace first, when there is one)
      location: form.location ?? (isNew ? meta.locations?.[0] : undefined) };
    await req(`/api/connections/${name}`, "PUT", body);
    await reload(name);
    setMsg({ text: t("conn.saved") });
  });
  const saveSecret = (useEnv: boolean) => run(async () => {
    if (!sel) return;
    await req(`/api/connections/${sel}/secret`, "PUT", useEnv ? { env: envVar } : { value: secret });
    setSecret(""); setEnvVar("");
    await reload(sel);
    setMsg({ text: useEnv ? t("conn.secretEnv") : t("conn.secretStored") });
  });
  const test = () => run(async () => {
    if (!sel) return;
    const r = await req<{ ok: boolean; status?: number; elapsed_ms?: number; detail: string }>(`/api/connections/${sel}/test`, "POST");
    setTestOut({ ok: r.ok, text: `${r.ok ? t("conn.testOk") : t("conn.testFailed")} · ${r.status ? `HTTP ${r.status} · ` : ""}${r.elapsed_ms ? `${r.elapsed_ms} ms · ` : ""}${r.detail}` });
  });
  const remove = () => run(async () => {
    if (!sel || !(await dialog.confirm({ title: t("conn.deleteTitle"), message: t("conn.confirmDelete", { name: sel }),
      ok: t("conn.delete"), danger: true }))) return;
    await req(`/api/connections/${sel}`, "DELETE");
    setSel(null); setForm(null); setBase("null");
    await reload(null);
  });
  const startSignIn = () => run(async () => {
    if (!sel) return;
    const r = await req<{ url: string }>(`/api/connections/${sel}/oauth/start`, "POST");
    window.open(r.url, "_blank", "noopener");
    setMsg({ text: t("conn.signInOpened") });
  });
  const signOut = () => run(async () => {
    if (!sel) return;
    await req(`/api/connections/${sel}/oauth`, "DELETE");
    await reload(sel);
  });
  // website: a visible browser window where the person signs in (the studio never types it)
  const webSignIn = () => run(async () => {
    if (!sel) return;
    await req(`/api/connections/${sel}/browser/sign-in`, "POST");
    setMsg({ text: t("conn.webSignInOpened") });
    await reload(sel);
  });
  const webSignOut = () => run(async () => {
    if (!sel || !(await dialog.confirm({ title: t("conn.webSignOutTitle"), message: t("conn.webSignOutMessage"),
      ok: t("conn.signOut"), danger: true }))) return;
    await req(`/api/connections/${sel}/browser`, "DELETE");
    await reload(sel);
  });
  // website: record an action while the person clicks on the site (a draft, saved with the rest)
  const startRecord = () => run(async () => {
    if (!sel) return;
    const r = await req<Omit<Recorded, "name">>(`/api/connections/${sel}/browser/record`, "POST", { banner: t("conn.recordBanner") });
    setRec({ ...r, name: sel });
    setFixed(new Set());
    setAllowPost(false);
    setMsg({ text: t("conn.recordOpened") });
  });
  const stopRecord = () => run(async () => {
    if (rec) await req(`/api/connections/${rec.name}/browser/record`, "DELETE");
  });
  const discardRecord = () => run(async () => {
    if (rec && !rec.recording) await req(`/api/connections/${rec.name}/browser/record`, "DELETE");
    setRec(null);
  });
  const addRecorded = () => run(async () => {
    if (!rec || !form) return;
    const action = freeActionName(form.actions_yaml ?? "");
    const keep = [...fixed].map(encodeURIComponent).join(",");
    const r = await req<Omit<Recorded, "name">>(
      `/api/connections/${rec.name}/browser/record?action=${action}&fixed=${keep}&allow_post=${allowPost}`, "GET");
    if (!r.yaml) return;
    const old = (form.actions_yaml ?? "").trimEnd();
    set({ actions_yaml: (old ? `${old}
` : "") + r.yaml });
    await req(`/api/connections/${rec.name}/browser/record`, "DELETE");
    setRec(null);
    setMsg({ text: t("conn.recordAdded", { name: action }) });
  });
  const recHere = rec && rec.name === sel ? rec : null;
  // run one saved read action now (a website one in a visible window) and show what an agent gets
  const testAction = (action: string, again?: Record<string, string>) => run(async () => {
    if (!sel || !saved) return;
    const params = Object.entries(saved.actions?.[action]?.params ?? {}) as [string, { description?: string }][];
    let values: Record<string, string> = again ?? {};
    if (params.length && !again) {
      const got = await dialog.form({ title: t("conn.actionTestTitle", { name: action }), ok: t("conn.actionTest"),
        fields: params.map(([k, x]) => ({ key: k, label: k, hint: x?.description })) });
      if (!got) return;
      values = got;
    }
    setTested(null);
    setMsg({ text: t(saved.type === "website" ? "conn.actionTestingWeb" : "conn.actionTesting") });
    const r = await req<{ ok: boolean; result?: unknown; error?: string; blocked?: string[] }>(
      `/api/connections/${sel}/actions/${action}/test`, "POST", { params: values });
    setMsg(null);
    const now = Date.now() / 1000;
    setLastTests((old) => ({ ...old, [action]: { ...r, params: values, ts: now } }));
    setTested({ action, ok: r.ok, text: r.ok ? JSON.stringify(r.result, null, 2) : String(r.error),
      blocked: r.blocked, params: values, ts: now });
  });
  // the test failed and the read action blocked POST requests: allow them (the person decides) and
  // test again with the same values
  const allowPostAndRetest = () => run(async () => {
    if (!sel || !tested) return;
    await req(`/api/connections/${sel}/actions/${tested.action}/allow-post`, "POST", { allow: true });
    await reload(sel);
    testAction(tested.action, tested.params);
  });
  const setWeb = (p: Partial<NonNullable<Conn["web"]>>) => setForm((f) => (f ? { ...f, web: { ...f.web, ...p } } : f));
  const withPreset = (base: Conn, key: string): Conn => {
    const p = meta.oauth_presets[key];
    return !p ? base : {
      ...base, type: "http_api", base_url: p.base_url, test_path: p.test_path,
      auth: { method: "oauth_browser", client_id: base.auth.client_id ?? "", token_auth: "body", token_in: "header",
        authorize_params: {}, exchange: null, ...p.auth },
    };
  };
  const applyPreset = (key: string) => {
    if (!form) return;
    setForm(withPreset(form, key));
    if (isNew && !name) setName(key);
  };
  /** Shows another connector, the type picker or a new one, after asking about unsaved edits. */
  const show = async (next: { sel: string | null; name: string; form: Conn | null; picking?: boolean }) => {
    if (!(await guard())) return;
    setSel(next.sel); setName(next.name); setForm(next.form); setBase(JSON.stringify(next.form));
    setPicking(!!next.picking); setMsg(null); setTestOut(null);
  };
  const newFromPreset = (key: string) => show({ sel: "", name: key, form: withPreset(blank("http_api", meta), key) });
  const newOfType = (k: string) => show({ sel: "", name: "", form: blank(k, meta) });
  const revert = () => { if (saved) { setForm(structuredClone(saved)); setBase(JSON.stringify(saved)); } setMsg(null); };
  const typeLabel = (k: string) => tOr(`conn.type.${k}`, meta.types[k]?.label ?? k);
  /** What a list row says about a connector: ready, no secret, not signed in. */
  const stateOf = (c: Conn): { key: string; tone: string } =>
    c.secret && !c.secret.set && !c.secret.optional ? { key: "conn.state.noSecret", tone: "warn" }
      : c.oauth && !c.oauth.signed_in ? { key: "conn.state.signedOut", tone: "warn" }
      : c.type === "website" && !c.web_session?.profile ? { key: "conn.state.signedOut", tone: "warn" }
      : { key: "conn.state.ready", tone: "ok" };

  const noSecret = !!(m?.secret && !m.optional && !savedSecret?.set);
  // a website is tested with its browser session: none yet, nothing to test
  const noSession = form?.type === "website" && !saved?.web_session?.profile;
  const secretCard = form && m?.secret && (
    <div className="conn-status-row">
      <span className="conn-status-label">{t("conn.secret", { name: m.secret })}</span>
      {isNew ? <span className="muted small">{t("conn.saveFirst")}</span>
        : savedSecret?.set ? <span className="tag ok">{t("conn.secretSet", { source: savedSecret.source ?? "" })}</span>
          : m.optional ? <span className="tag">{t("conn.secretOptional")}</span>
            : <span className="tag warn">{t("conn.secretMissing")}</span>}
      {!isNew && <div className="conn-secret-set">
        <div className="row">
          <input type="password" autoComplete="new-password" placeholder={t("conn.secretValue")} aria-label={t("conn.secretValue")}
            value={secret} onChange={(e) => setSecret(e.target.value)} />
          <button className="small" disabled={!secret || busy} onClick={() => saveSecret(false)}>{t("conn.keepSecret")}</button>
        </div>
        <div className="row">
          <input placeholder={t("conn.envVar")} aria-label={t("conn.envVar")} value={envVar} onChange={(e) => setEnvVar(e.target.value.toUpperCase())} />
          <button className="small" disabled={!/^[A-Z_][A-Z0-9_]*$/.test(envVar) || busy} onClick={() => saveSecret(true)}>{t("conn.use")}</button>
        </div>
        <span className="field-hint">{t("conn.secretNever")}</span>
      </div>}
    </div>);
  const oauthCard = form && method === "oauth_browser" && (
    <div className="conn-status-row">
      <span className="conn-status-label">{t("conn.signin")}</span>
      {signIn?.signed_in
        ? <span className="tag ok">{signIn.expires_at ? t("conn.signedInUntil", { date: fmtDate(signIn.expires_at) }) : t("conn.signedIn")}
          {signIn.refreshable ? ` · ${t("conn.renews")}` : ""}</span>
        : <span className="tag warn">{t("conn.notSignedIn")}</span>}
      {isNew || saved?.auth.method !== "oauth_browser"
        ? <span className="field-hint">{t("conn.signInSaveFirst")}</span>
        : <span className="row">
          <button className="small btn-run" disabled={busy || dirty} title={dirty ? t("conn.saveFirstTest") : undefined} onClick={startSignIn}>{t("conn.signInBtn")}</button>
          {signIn?.signed_in && <button className="small" disabled={busy} onClick={signOut}>{t("conn.signOut")}</button>}
        </span>}
    </div>);
  const webCard = form?.type === "website" && (
    <div className="conn-status-row">
      <span className="conn-status-label">{t("conn.webSession")}</span>
      {saved?.web_session?.signing_in ? <span className="tag">{t("conn.webSigningIn")}</span>
        : saved?.web_session?.profile ? <span className="tag ok">{t("conn.webHasSession")}</span>
          : <span className="tag warn">{t("conn.notSignedIn")}</span>}
      {isNew ? <span className="field-hint">{t("conn.signInSaveFirst")}</span>
        : <span className="row">
          <button className="small btn-run" disabled={busy || dirty || !!saved?.web_session?.signing_in} title={dirty ? t("conn.saveFirstTest") : undefined} onClick={webSignIn}>{t("conn.signInBtn")}</button>
          {saved?.web_session?.signing_in && <button className="small" onClick={() => reload(sel)}>{t("conn.webRefresh")}</button>}
          {saved?.web_session?.profile && <button className="small" disabled={busy} onClick={webSignOut}>{t("conn.signOut")}</button>}
        </span>}
      <span className="field-hint">{t("conn.webSessionHint")}</span>
    </div>);

  const foot = form && <>
    <button className="primary" disabled={busy || !dirty} aria-disabled={!dirty} onClick={save}>{t("conn.save")}</button>
    {!isNew && <button disabled={busy || !dirty} onClick={revert}>{t("modal.revert")}</button>}
    {msg && <span className={`msg${msg.bad ? " bad" : ""}`} title={msg.text}>{msg.text}</span>}
    <span className="grow" />
    {!isNew && sel && <MoreMenu label={t("conn.moreFor", { name: sel })} className="lib-more" items={[
      { label: t("copy.button"), title: t("copy.connectorTitle"), onSelect: () => acts.copyTo({ kind: "connector", name: sel }, sel) },
      { label: t("copy.moveButton"), title: t("copy.moveConnectorTitle"),
        onSelect: () => acts.copyTo({ kind: "connector", name: sel }, sel, "move").then((r) => r && reload()) },
      { kind: "sep" },
      { label: t("conn.deleteConnector"), danger: true, onSelect: remove },
    ]}>⋯ {t("libm.more")}</MoreMenu>}
  </>;
  const groups: [string, string[]][] = [
    ["conn.groupServices", Object.keys(meta.types).filter((k) => typeGroup(k) === "service")],
    ["conn.groupWeb", Object.keys(meta.types).filter((k) => typeGroup(k) === "web")],
  ];

  return (
    <Modal title={t("conn.title")} meta={t("conn.meta")} metaTitle={`${shortPath(meta.file)}\n${meta.file}`} onClose={onClose}
      dirty={dirty} className="conns" foot={foot} live={testOut?.text ?? msg?.text ?? ""}>
      <div className="conns-body">
        <div className="conns-list">
          <button className="small conn-new" onClick={() => show({ sel: null, name: "", form: null, picking: true })}>+ {t("conn.new")}</button>
          {Object.entries(meta.connections).map(([n, c]) => {
            const st = stateOf(c);
            return (
              <button key={n} className={`conn-item${sel === n ? " on" : ""}`} aria-current={sel === n}
                onClick={() => { if (n !== sel) show({ sel: n, name: n, form: structuredClone(c) }); }}>
                <b>{n}</b>
                <span className="conn-item-meta">{typeLabel(c.type)} · {c.environment ?? "dev"}
                  {c.location && c.location !== "local" ? ` · ${locLabel(t, c.location)}` : ""}</span>
                <span className="conn-item-tags"><span className={`tag ${st.tone}`}>{tOr(st.key, st.key)}</span>
                  <span className={`tag${c.access === "write" ? " warn" : ""}`}>{t(c.access === "write" ? "conn.tagWrite" : "conn.tagRead")}</span></span>
              </button>);
          })}
        </div>

        {picking ? (
          <div className="conns-form">
            <h3 className="conn-pick-title">{t("conn.pickType")}</h3>
            {groups.map(([g, keys]) => keys.length > 0 && <div key={g}>
              <span className="field-label">{tOr(g, g)}</span>
              <div className="conn-types">{keys.map((k) => (
                <button key={k} className="conn-type" onClick={() => newOfType(k)}>
                  <b>{typeLabel(k)}</b><span className="muted small">{tOr(`conn.typeHint.${k}`, "")}</span></button>))}</div>
            </div>)}
            <span className="field-label">{t("conn.appsSignIn")}</span>
            <div className="conn-types">{Object.entries(meta.oauth_presets).map(([k, p]) => (
              <button key={k} className="conn-type" onClick={() => newFromPreset(k)}><b>{p.label}</b>
                <span className="muted small">{t("conn.presetTile")}</span></button>))}</div>
          </div>
        ) : form && tp && m ? (
          <div className="conns-form">
            <div className="conn-head">
              {isNew
                ? <label className="field grow"><span className="field-label">{t("conn.name")}</span>
                  <input value={name} placeholder={t("conn.namePlaceholder")} onChange={(e) => setName(e.target.value)} /></label>
                : <h3 className="conn-name">{name}</h3>}
              <span className="tag">{typeLabel(form.type)}</span>
              <span className={`tag env-${form.environment ?? "dev"}`}>{form.environment ?? "dev"}</span>
              <span className={`tag${form.access === "write" ? " warn" : ""}`} title={t("conn.access")}>
                {t(form.access === "write" ? "conn.tagWrite" : "conn.tagRead")}</span>
            </div>

            <div className="conn-status" role="group" aria-label={t("conn.statusTitle")}>
              {secretCard}{oauthCard}{webCard}
              <div className="conn-status-row">
                <button className="small btn-run" disabled={busy || isNew || noSecret || noSession || dirty} onClick={test}
                  title={isNew || dirty ? t("conn.saveFirstTest") : noSecret ? t("conn.secretFirst") : noSession ? t("conn.signInFirst") : undefined}>▶ {t("conn.test")}</button>
                {!isNew && (dirty ? <span className="muted small">{t("conn.saveFirstTest")}</span>
                  : noSecret ? <span className="muted small">{t("conn.secretFirst")}</span>
                  : noSession && <span className="muted small">{t("conn.signInFirst")}</span>)}
                {testOut && <span className={`conn-test-line ${testOut.ok ? "ok" : "bad"}`}>{testOut.text}</span>}
              </div>
            </div>

            <label className="field"><span className="field-label">{t("conn.description")}</span>
              <input value={form.description ?? ""} placeholder={t("conn.descriptionPlaceholder")} onChange={(e) => set({ description: e.target.value })} /></label>
            <div className="grid2">
              <label className="field"><span className="field-label">{t("conn.baseUrl")}</span>
                <input value={form.base_url ?? ""} placeholder={tp.base_url ?? "https://api.example.com"} onChange={(e) => set({ base_url: e.target.value || null })} /></label>
              {form.type !== "website"
                ? <label className="field"><span className="field-label">{t("conn.testPath")}</span>
                  <input value={form.test_path ?? ""} placeholder={tp.test_path} onChange={(e) => set({ test_path: e.target.value || null })} /></label>
                : <span />}
            </div>
            <div className="grid2">
              <label className="field"><span className="field-label">{t("conn.environment")}</span>
                <select value={form.environment ?? "dev"} onChange={(e) => set({ environment: e.target.value })}>
                  {meta.environments.map((x) => <option key={x}>{x}</option>)}</select></label>
              {form.type === "azure_devops" ? (
                <label className="field"><span className="field-label">{t("conn.organization")}</span>
                  <input value={form.organization ?? ""} placeholder={t("conn.organizationPlaceholder")} onChange={(e) => set({ organization: e.target.value || null })} /></label>
              ) : form.type === "atlassian" ? (
                <label className="field"><span className="field-label">{t("conn.atlassianSite")}</span>
                  <input value={form.organization ?? ""} placeholder={t("conn.atlassianSitePlaceholder")} onChange={(e) => set({ organization: e.target.value || null })} /></label>
              ) : <span />}
            </div>

            <Section id="access" type={form.type} title={t("conn.secAccess")} open={isNew}>
              <label className="field"><span className="field-label">{t("conn.access")}</span>
                <select value={form.access ?? "read"} onChange={(e) => set({ access: e.target.value })}>
                  <option value="read">{t("conn.accessRead")}</option>
                  <option value="write">{t("conn.accessWrite")}</option>
                </select>
                {form.access === "write" && <span className="field-hint">{t("conn.accessWriteHint")}</span>}</label>
              <label className="field"><span className="field-label">{t("conn.allowedPaths")}</span>
                <textarea className="mono" rows={2} defaultValue={(form.allowed_paths ?? []).join("\n")} key={`${sel}-paths`}
                  placeholder={t("conn.allowedPathsPlaceholder")}
                  onBlur={(e) => set({ allowed_paths: e.target.value.split("\n").map((s) => s.trim()).filter(Boolean) })} />
                <span className="field-hint">{t("conn.allowedPathsHint")}</span></label>
              {(meta.locations ?? ["local"]).length > 1 && (
                <label className="field"><span className="field-label">{t("loc.where")}</span>
                  <select value={form.location ?? meta.locations?.[0] ?? "local"} onChange={(e) => set({ location: e.target.value })}>
                    {meta.locations!.map((l) => <option key={l} value={l}>{locLabel(t, l)}</option>)}
                  </select>
                  <span className="field-hint">{t("loc.connWhereHint")}</span></label>)}
            </Section>

            <Section id="auth" type={form.type} title={t("conn.secAuth")} open={isNew}>
              <AuthFields form={form} meta={meta} sel={sel} setAuth={setAuth} setWeb={setWeb} applyPreset={applyPreset} />
            </Section>

            <Section id="instructions" type={form.type} title={t("conn.secInstructions")}>
              <p className="muted small">{t("conn.instructionsHint")}</p>
              <div className="field">
                <textarea className="conn-instructions" rows={10} value={form.instructions ?? ""}
                  aria-label={t("conn.instructions")} placeholder={t("conn.instructionsPlaceholder")}
                  onChange={(e) => set({ instructions: e.target.value })} />
                <div className="row">
                  {!form.instructions?.trim() && (
                    <button type="button" className="small" onClick={() => set({ instructions: t("conn.instructionsOutline") })}>
                      {t("conn.instructionsInsertOutline")}</button>)}
                  <span className="muted small">{t("conn.instructionsChars", { n: (form.instructions ?? "").length })}</span>
                </div>
              </div>
            </Section>

            <Section id="actions" type={form.type} title={t("conn.secActions")}>
              <p className="muted small">{t("conn.actionsHint")}</p>
              {Object.keys(saved?.actions ?? {}).length > 0 && (
                <ul className="conn-actions">
                  {Object.entries(saved!.actions!).map(([n, a]) => (
                    <li key={n}><code>{n}</code>
                      <span className={`tag${a.access === "write" ? " warn" : ""}`}>{t(a.access === "write" ? "conn.accessWrite" : "conn.accessRead")}</span>
                      {a.path && <code className="muted">{a.method ?? "GET"} {a.path}</code>}
                      <span className="muted small">{a.description}</span>
                      {a.access !== "write" && (
                        <button className="small btn-run" disabled={busy} title={t("conn.actionTestHint")}
                          onClick={() => testAction(n)}>▶ {t("conn.actionTest")}</button>)}
                      {lastTests[n] && tested?.action !== n && (
                        <button className="small link" onClick={() => showTest(n, lastTests[n])}>
                          {t(lastTests[n].ok ? "conn.lastTestOk" : "conn.lastTestFailed")}</button>)}</li>))}
                </ul>)}
              {tested && saved?.actions?.[tested.action] && (
                <div className={`conn-test-out${tested.ok ? "" : " bad"}`}>
                  <b>{t(tested.ok ? "conn.actionTestOk" : "conn.actionTestFailed", { name: tested.action })}</b>
                  {tested.ts && <span className="muted small"> · {new Date(tested.ts * 1000).toLocaleString(LANGS[lang].html)}
                    {Object.keys(tested.params).length > 0 && ` · ${Object.entries(tested.params).map(([k, v]) => `${k}=${v}`).join(", ")}`}</span>}
                  <button className="small link" onClick={() => setTested(null)}>{t("conn.close")}</button>
                  <pre>{tested.text}</pre>
                  {!tested.ok && (tested.blocked?.length ?? 0) > 0 && saved?.type === "website" && <>
                    <span className="field-hint">{t("conn.allowPostHint")}</span>
                    <div className="row"><button className="small btn-run" disabled={busy} onClick={allowPostAndRetest}>
                      {t("conn.allowPostRetest")}</button></div>
                  </>}
                </div>)}
              <label className="check">
                <input type="checkbox" checked={!!form.actions_only} onChange={(e) => set({ actions_only: e.target.checked })} />
                {t("conn.actionsOnly")}
              </label>
              <div className="field">
                <textarea className="conn-instructions" rows={10} value={form.actions_yaml ?? ""} spellCheck={false}
                  aria-label={t("conn.actions")} placeholder={t("conn.actionsPlaceholder")}
                  onChange={(e) => set({ actions_yaml: e.target.value })} />
                {!form.actions_yaml?.trim() && (
                  <div className="row"><button type="button" className="small"
                    onClick={() => set({ actions_yaml: form.type === "website" ? WEB_ACTIONS_EXAMPLE : API_ACTIONS_EXAMPLE })}>
                    {t("conn.actionsInsertExample")}</button></div>)}
              </div>
              {form.type === "website" && (
                <div className="secret-box">
                  <b>{t("conn.record")}</b>
                  <span className="field-hint">{t("conn.recordHint")}</span>
                  {isNew ? <span className="field-hint">{t("conn.signInSaveFirst")}</span>
                    : !recHere ? (
                      <div className="row">
                        <button className="small btn-run" disabled={busy || dirty || !!saved?.web_session?.signing_in} title={dirty ? t("conn.saveFirstTest") : undefined} onClick={startRecord}>
                          ● {t("conn.recordBtn")}</button>
                      </div>)
                    : <>
                      <span className="tag">{t(recHere.recording ? "conn.recording" : "conn.recordDone", { n: recHere.steps.length })}</span>
                      {recHere.steps.length > 0 && (
                        <ol className="rec-steps">
                          {recHere.steps.map((s, i) => <li key={i}><code>{stepLine(s)}</code></li>)}
                        </ol>)}
                      {Object.keys(recHere.typed ?? {}).length > 0 && <>
                        <span className="field-label">{t("conn.recordTyped")}</span>
                        <span className="field-hint">{t("conn.recordTypedHint")}</span>
                        <ul className="rec-typed">
                          {Object.entries(recHere.typed ?? {}).map(([p, x]) => (
                            <li key={p}>
                              <code>{p}</code>
                              <span className="muted small">{x.label}: «{x.value}»</span>
                              <label className="check">
                                <input type="checkbox" checked={fixed.has(p)} onChange={(e) => setFixed((old) => {
                                  const n = new Set(old);
                                  if (e.target.checked) n.add(p); else n.delete(p);
                                  return n;
                                })} />
                                {t("conn.recordFixed")}
                              </label>
                            </li>))}
                        </ul>
                      </>}
                      {recHere.warnings.map((w, i) => <span key={i} className="field-hint warn-text">{localizeServer(w, w.msg, lang)}</span>)}
                      {recHere.posted && !recHere.recording && <>
                        <label className="check">
                          <input type="checkbox" checked={allowPost} onChange={(e) => setAllowPost(e.target.checked)} />
                          {t("conn.recordAllowPost")}
                        </label>
                        <span className="field-hint">{t("conn.allowPostHint")}</span>
                      </>}
                      {recHere.problems.map((p, i) => <span key={i} className="field-hint warn-text">{p}</span>)}
                      {recHere.error && <span className="msg bad">{recHere.error}</span>}
                      <div className="row">
                        {recHere.recording
                          ? <button className="small" disabled={busy} onClick={stopRecord}>{t("conn.recordStop")}</button>
                          : <>
                            {recHere.steps.length > 0 && (
                              <button className="small primary" disabled={busy} onClick={addRecorded}>{t("conn.recordAdd")}</button>)}
                            <button className="small" disabled={busy} onClick={discardRecord}>{t("conn.recordDiscard")}</button>
                          </>}
                      </div>
                    </>}
                </div>)}
            </Section>
          </div>
        ) : (
          <div className="conns-form muted">
            <p>{t("conn.empty")} <code>connections.http_get</code> {t("conn.emptyEnd")}</p>
            {msg && <p className={`msg${msg.bad ? " bad" : ""}`}>{msg.text}</p>}
          </div>
        )}
      </div>
    </Modal>
  );
}
