// "Move to Claude Code": the plan of moving a studio flow (nothing written) and the move itself.
// The server answers errors as {code, msg, params, …} in `detail`; no React here.
import { call, MUTATE } from "./api.ts";
import type { ServerParam } from "./i18n/server";

/** A message of the plan (lost, info) or a problem of the new flow. */
export interface MoveMsg { code: string; msg: string; params?: Record<string, ServerParam> }
export interface MovePlan {
  skill_name: string;
  files: { path: string; kind: "agent" | "skill" | "studio"; exists: boolean }[];
  agents: { name: string; description: string; tools: string[]; model: string | null; path: string }[];
  lost: MoveMsg[];
  info: MoveMsg[];
  when_from_if: { edge: string; if: string; when: string }[];
  problems: MoveMsg[];
  moved_to: string;
}
/** An error of the move: its message and, for "files exist", the paths. */
export interface MoveFailure extends MoveMsg { paths?: string[]; private_terms?: string[] }

const url = (name: string) => `/api/flows/${encodeURIComponent(name)}/to-claude-code`;
const body = (root: string) => JSON.stringify({ root });

export function failure(status: number, data: unknown): MoveFailure {
  const d = (data as { detail?: unknown }).detail;
  if (d && typeof d === "object" && "msg" in d) return d as MoveFailure;
  const first = Array.isArray(d) ? (d[0] as { msg?: string } | undefined)?.msg : undefined;
  return { code: "", msg: typeof d === "string" ? d : first ?? `HTTP ${status}` };
}

export async function planMove(name: string, root: string): Promise<{ plan: MovePlan } | { error: MoveFailure }> {
  const r = await call<MovePlan>(url(name), { method: "POST", headers: MUTATE, body: body(root) }, [409]);
  if (r.status === 409 || r.status === 422) return { error: failure(r.status, r.data) };
  return { plan: r.data };
}

/** Writes the files; resolves the new flow's name, or the refusal (files exist, private terms…). */
export async function applyMove(name: string, root: string): Promise<{ name: string } | { error: MoveFailure }> {
  const r = await call<{ name: string }>(`${url(name)}/apply`, { method: "POST", headers: MUTATE, body: body(root) }, [409]);
  if (r.status === 409 || r.status === 422) return { error: failure(r.status, r.data) };
  return r.data;
}

/** A file path as the root shows it: from `.claude/` on, with forward slashes. */
export function relPath(p: string): string {
  const s = p.replace(/\\/g, "/");
  const i = s.indexOf("/.claude/");
  return i >= 0 ? s.slice(i + 1) : s;
}
