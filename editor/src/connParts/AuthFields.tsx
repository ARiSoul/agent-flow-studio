/** The sign-in settings of a connector: preset, method and its fields (API key header, user, client
 * credentials, scope, sign-in on a page with its URLs and token options), and a website's sign-in
 * page, browser and session markers. */
import { useI18n } from "../i18n";
import { ENTRA_TYPES, lines, unlines, type Auth, type Conn, type Meta } from "./model";

export function AuthFields({ form, meta, sel, setAuth, setWeb, applyPreset }: {
  form: Conn; meta: Meta; sel: string | null;
  setAuth: (p: Partial<Auth>) => void; setWeb: (p: Partial<NonNullable<Conn["web"]>>) => void; applyPreset: (key: string) => void;
}) {
  const { t, tOr } = useI18n();
  const tp = meta.types[form.type];
  const method = form.auth.method;
  const generic = form.type === "http_api";
  return <>
    {generic && (
      <label className="field"><span className="field-label">{t("conn.preset")}</span>
        <select value="" onChange={(e) => applyPreset(e.target.value)}>
          <option value="">{t("conn.presetNone")}</option>
          {Object.entries(meta.oauth_presets).map(([k, p]) => <option key={k} value={k}>{p.label}</option>)}
        </select>
        <span className="field-hint">{t("conn.presetHint")}</span></label>)}
    <label className="field"><span className="field-label">{t("conn.method")}</span>
      <select value={form.auth.method} onChange={(e) => setAuth({ method: e.target.value,
        // these two only exist for sign-in on a page; the server refuses them otherwise
        ...(e.target.value !== "oauth_browser" ? { token_in: "header", exchange: null } : {}) })}>
        {tp.methods.map((x) => <option key={x} value={x}>{tOr(`conn.methodLabel.${x}`, meta.methods[x].label)}</option>)}</select></label>
    {method === "api_key" && (
      <label className="field"><span className="field-label">{t("conn.header")}</span>
        <input value={form.auth.header ?? "X-API-Key"} onChange={(e) => setAuth({ header: e.target.value })} /></label>)}
    {method === "basic" && (
      <label className="field"><span className="field-label">{form.type === "atlassian" ? t("conn.email") : t("conn.username")}</span>
        <input value={form.auth.username ?? ""} onChange={(e) => setAuth({ username: e.target.value })} />
        {form.type === "atlassian" && <span className="field-hint">{t("conn.atlassianHint")}</span>}</label>)}
    {method === "client_credentials" && (
      <div className="grid2">
        {generic
          ? <label className="field"><span className="field-label">{t("conn.tokenUrl")}</span>
            <input value={form.auth.token_url ?? ""} placeholder="https://…/oauth2/token" onChange={(e) => setAuth({ token_url: e.target.value })} /></label>
          : <label className="field"><span className="field-label">Tenant ID</span>
            <input value={form.auth.tenant_id ?? ""} onChange={(e) => setAuth({ tenant_id: e.target.value })} /></label>}
        <label className="field"><span className="field-label">Client ID</span>
          <input value={form.auth.client_id ?? ""} onChange={(e) => setAuth({ client_id: e.target.value })} /></label>
      </div>)}
    {(method === "client_credentials" || method === "azure_cli" || method === "managed_identity") && (
      <label className="field"><span className="field-label">Scope</span>
        <input value={form.auth.scope ?? ""} placeholder={t("conn.scopeDefault")} onChange={(e) => setAuth({ scope: e.target.value || null })} /></label>)}
    {(method === "azure_cli" || method === "gh_cli") && (
      <p className="muted small">{t("conn.cliSession", { cmd: method === "azure_cli" ? "az login" : "gh auth login" })}</p>)}
    {method === "managed_identity" && <>
      <label className="field"><span className="field-label">{t("conn.miClientId")}</span>
        <input value={form.auth.client_id ?? ""} onChange={(e) => setAuth({ client_id: e.target.value || null })} /></label>
      <p className="muted small">{t("conn.miHint")}</p>
    </>}
    {method === "oauth_browser" && <>
      <div className="grid2">
        <label className="field"><span className="field-label">{t("conn.clientIdOauth")}</span>
          <input value={form.auth.client_id ?? ""} onChange={(e) => setAuth({ client_id: e.target.value })} /></label>
        {ENTRA_TYPES.has(form.type) && (
          <label className="field"><span className="field-label">Tenant ID</span>
            <input value={form.auth.tenant_id ?? ""} placeholder={t("conn.tenantOptional")} onChange={(e) => setAuth({ tenant_id: e.target.value || null })} /></label>)}
      </div>
      <div className="grid2">
        <label className="field"><span className="field-label">{t("conn.authorizeUrl")}</span>
          <input value={form.auth.authorize_url ?? ""} placeholder={tp.oauth?.authorize_url ?? "https://…/authorize"} onChange={(e) => setAuth({ authorize_url: e.target.value || null })} /></label>
        <label className="field"><span className="field-label">{t("conn.tokenUrl")}</span>
          <input value={form.auth.token_url ?? ""} placeholder={tp.oauth?.token_url ?? "https://…/token"} onChange={(e) => setAuth({ token_url: e.target.value || null })} /></label>
      </div>
      <label className="field"><span className="field-label">Scope</span>
        <input value={form.auth.scope ?? ""} placeholder={tp.oauth?.scope ?? ""} onChange={(e) => setAuth({ scope: e.target.value || null })} /></label>
      {generic && <>
        <div className="grid2">
          <label className="field"><span className="field-label">{t("conn.tokenIn")}</span>
            <select value={form.auth.token_in ?? "header"} onChange={(e) => setAuth({ token_in: e.target.value as Auth["token_in"] })}>
              <option value="header">{t("conn.tokenInHeader")}</option>
              <option value="query">{t("conn.tokenInQuery")}</option>
            </select></label>
          <label className="field"><span className="field-label">{t("conn.tokenAuth")}</span>
            <select value={form.auth.token_auth ?? "body"} onChange={(e) => setAuth({ token_auth: e.target.value as Auth["token_auth"] })}>
              <option value="body">{t("conn.tokenAuthBody")}</option>
              <option value="basic">{t("conn.tokenAuthBasic")}</option>
            </select></label>
        </div>
        <label className="field"><span className="field-label">{t("conn.extraParams")}</span>
          <textarea className="mono" rows={2} defaultValue={lines(form.auth.authorize_params)} key={`${sel}-${form.auth.authorize_url}-params`}
            onBlur={(e) => setAuth({ authorize_params: unlines(e.target.value) })} />
          <span className="field-hint">{t("conn.extraParamsHint")}</span></label>
        {form.auth.exchange && <p className="muted small">{t("conn.exchange", { grant: form.auth.exchange.grant_type, url: form.auth.exchange.url })}</p>}
      </>}
      <label className="field"><span className="field-label">{t("conn.redirectUri")}</span>
        <code className="redirect">{meta.oauth_redirect_uri}</code>
        <span className="field-hint">{t("conn.redirectHint")}</span></label>
    </>}
    {form.type === "website" && <>
      <p className="muted small">{t("conn.webHint")}</p>
      <div className="grid2">
        <label className="field"><span className="field-label">{t("conn.webLoginUrl")}</span>
          <input value={form.web?.login_url ?? ""} placeholder="/login" onChange={(e) => setWeb({ login_url: e.target.value || null })} /></label>
        <label className="field"><span className="field-label">{t("conn.webBrowser")}</span>
          <select value={form.web?.browser ?? "msedge"} onChange={(e) => setWeb({ browser: e.target.value })}>
            <option value="msedge">Microsoft Edge</option>
            <option value="chrome">Google Chrome</option>
            <option value="chromium">Chromium (Playwright)</option>
          </select></label>
      </div>
      <div className="grid2">
        <label className="field"><span className="field-label">{t("conn.webSignedIn")}</span>
          <input className="mono" value={form.web?.signed_in_selector ?? ""} placeholder="#user-menu"
            onChange={(e) => setWeb({ signed_in_selector: e.target.value || null })} />
          <span className="field-hint">{t("conn.webSignedInHint")}</span></label>
        <label className="field"><span className="field-label">{t("conn.webSignedOut")}</span>
          <input className="mono" value={form.web?.signed_out_url ?? ""} placeholder="/login"
            onChange={(e) => setWeb({ signed_out_url: e.target.value || null })} />
          <span className="field-hint">{t("conn.webSignedOutHint")}</span></label>
      </div>
    </>}
  </>;
}
