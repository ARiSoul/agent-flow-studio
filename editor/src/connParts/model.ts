/** The Connectors window's data: the connector as the API gives it, the window's metadata, the
 * request helper (errors as text; private words named) and small helpers of the form. */
import { PRIVATE_TERMS } from "../api";
import type { ServerMsg } from "../i18n/server";

export const MUTATE = { "Content-Type": "application/json", "X-Flow-Editor": "1" };
export const SLUG = /^[a-z][a-z0-9_]{0,39}$/;
export const ENTRA_TYPES = new Set(["azure", "azure_devops", "microsoft_graph"]);

export interface Exchange { url: string; grant_type: string; token_param?: string }
export interface Auth {
  method: string; header?: string; username?: string | null; tenant_id?: string | null; client_id?: string | null;
  token_url?: string | null; scope?: string | null; authorize_url?: string | null;
  authorize_params?: Record<string, string>; token_auth?: "body" | "basic"; token_in?: "header" | "query";
  exchange?: Exchange | null;
}
export interface OAuthStatus { signed_in: boolean; expires_at: number | null; refreshable: boolean }
export interface Conn {
  type: string; description?: string; instructions?: string; environment?: string; base_url?: string | null; organization?: string | null;
  test_path?: string | null; allowed_paths?: string[]; auth: Auth; secrets?: Record<string, string>; access?: string;
  actions?: Record<string, { description: string; access?: string; method?: string; path?: string;
    params?: Record<string, unknown> }>;
  actions_yaml?: string; actions_only?: boolean;
  web?: { login_url?: string | null; signed_in_selector?: string | null; signed_out_url?: string | null;
    browser?: string; timeout_s?: number };
  web_session?: { profile: boolean; signing_in: boolean } | null;
  location?: string;  // "local" (connections.yaml) or an extension (its connections.yaml)
  secret?: { field: string | null; source: string | null; set: boolean; optional?: boolean };
  oauth?: OAuthStatus | null;
}
// a website action being recorded in a visible window (connections/recorder.py)
export interface Recorded {
  name: string;  // the connector
  recording: boolean; steps: Record<string, unknown>[]; params: Record<string, unknown>;
  typed?: Record<string, { label: string; value: string }>;  // param → what was typed (local only)
  posted?: boolean;  // the page sent POST requests while recording
  warnings: (ServerMsg & { msg: string })[]; problems: string[]; error: string | null; yaml?: string;
}
export const stepLine = (s: Record<string, unknown>) => {
  const [k, v] = Object.entries(s)[0] ?? ["?", ""];
  return `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`;
};
// recorded_1, recorded_2…: the first name not used in the actions text
export const freeActionName = (text: string) => {
  const used = new Set([...text.matchAll(/^([a-z][a-z0-9_]*):/gm)].map((m) => m[1]));
  let i = 1;
  while (used.has(`recorded_${i}`)) i++;
  return `recorded_${i}`;
};
export interface Preset { label: string; base_url: string; test_path: string; auth: Partial<Auth> }
export interface Meta {
  types: Record<string, { label: string; methods: string[]; base_url: string | null; test_path: string;
    oauth?: { authorize_url: string; token_url: string; scope: string } | null }>;
  methods: Record<string, { label: string; secret: string | null; optional?: boolean }>;
  environments: string[];
  file: string;
  oauth_redirect_uri: string;
  oauth_presets: Record<string, Preset>;
  connections: Record<string, Conn>;
  locations?: string[];
}

export async function req<T>(url: string, method: string, body?: unknown): Promise<T> {
  const r = await fetch(url, { method, headers: MUTATE, body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = (data as { detail?: unknown }).detail;
    const terms = (d as { private_terms?: string[] } | undefined)?.private_terms;
    if (terms) throw new Error(PRIVATE_TERMS + terms.join(", "));  // public: names private words
    throw new Error(Array.isArray(d) ? d.map((x: { msg: string }) => x.msg).join("; ") : String(d ?? r.statusText));
  }
  return data as T;
}

// examples for the actions editor (YAML; the server validates them on save)
export const API_ACTIONS_EXAMPLE = `get_ticket:
  description: Reads one ticket (summary, state, notes).
  path: /api/tickets/{number}
  query: {fields: "summary,state,notes"}
  params:
    number: {pattern: "INC[0-9]{7}", description: Ticket number}
add_note:
  description: Adds a work note to a ticket.
  access: write          # needs access: write; follows the flow autonomy (approval)
  method: POST
  path: /api/tickets/{number}/notes
  body: {text: "{text}"}
  params:
    number: {pattern: "INC[0-9]{7}"}
    text: {max_length: 2000}
`;
export const WEB_ACTIONS_EXAMPLE = `open_ticket:
  description: Opens a ticket and reads its summary and notes.
  params:
    number: {pattern: "INC[0-9]{7}"}
  steps:
    - goto: /ticket/{number}
    - click: "text=Notes"            # a tab
    - extract: {summary: "#summary", notes: ".notes"}
search_user:
  description: Searches a user by email and reads the result table.
  params:
    email: {pattern: "[^@\\\\s]+@[^@\\\\s]+"}
  steps:
    - goto: /users
    - fill: {selector: "input[name=q]", value: "{email}"}
    - press: {selector: "input[name=q]", key: Enter}
    - wait_for: "table.results"
    - extract_table: "table.results"
`;

/** The type picker's groups: services, then websites (the apps with a sign-in come after). */
export const typeGroup = (k: string) => (k === "website" ? "web" : "service");

export const blank = (type: string, meta: Meta): Conn => ({ type, environment: "dev", auth: { method: meta.types[type].methods[0] } });
export const lines = (o?: Record<string, string>) => Object.entries(o ?? {}).map(([k, v]) => `${k}=${v}`).join("\n");
export const unlines = (s: string) => Object.fromEntries(s.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
  const i = l.indexOf("=");
  return i < 0 ? [l, ""] : [l.slice(0, i).trim(), l.slice(i + 1).trim()];
}));
