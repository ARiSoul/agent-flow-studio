/** Pure helpers of the editor's canvas: the first view of a flow, where a clicked tile goes and
 * how it is linked, and the editor's own warning about placeholder prompts. */
import { en } from "../i18n/en";
import { es } from "../i18n/es";
import { pt } from "../i18n/pt";
import { inputsBox, nodeNames, nodeSize, type NodeStyle } from "../model";
import type { Doc, FlowRaw, Validation } from "../types";
import type { PaletteKind } from "./shared";

/** Fit the flow at a zoom where the cards stay readable (0.8–1). */
export const FIT = { padding: 0.15, minZoom: 0.8, maxZoom: 1 };
const WIDE_MIN = 0.65;  // the first view may go this low so a slightly wide flow shows whole

/** The first view of a flow in a canvas of W × H, from the flow's own layout: all of it at a
 * readable zoom (0.8–1); a slightly wide flow whole across down to 0.65; a flow too big for that
 * shows its start at the top. Null when the flow has no node to show. */
export function firstView(spec: FlowRaw, style: NodeStyle, W: number, H: number): { x: number; y: number; zoom: number } | null {
  const boxes = nodeNames(spec).map((n) => {
    const p = spec.layout?.[n] ?? { x: 0, y: 0 };
    const z = nodeSize(spec, n, style);
    return { x: p.x, y: p.y, w: z.w, h: z.h };
  });
  const ib = inputsBox(spec);  // the run inputs card above the start counts too
  if (ib) boxes.push(ib);
  if (!boxes.length) return null;
  const x0 = Math.min(...boxes.map((b) => b.x)), x1 = Math.max(...boxes.map((b) => b.x + b.w));
  const y0 = Math.min(...boxes.map((b) => b.y)), y1 = Math.max(...boxes.map((b) => b.y + b.h));
  const M = 48;  // room for the canvas tools and the edges
  const fitW = (W - M) / (x1 - x0), fitH = (H - M - 56) / (y1 - y0);
  const zoom = fitW < FIT.minZoom && fitW >= WIDE_MIN ? fitW : Math.max(FIT.minZoom, Math.min(FIT.maxZoom, fitW, fitH));
  const start = spec.layout?.[spec.start];
  // centred across when it fits; a flow arranged left to right that is too wide shows its left
  // end (its start), as a tall one shows its top
  const across = (spec.arrange ?? "vertical") !== "vertical" && fitW < zoom;
  const x = across ? M / 2 - x0 * zoom : W / 2 - ((x0 + x1) / 2) * zoom;
  const y = fitH >= zoom || !start ? 56 + (H - 56) / 2 - ((y0 + y1) / 2) * zoom : 56 - (ib ? ib.y : start.y) * zoom;
  return { x, y, zoom };
}

/** Where a node added with a click goes: under the node `after` (else under the lowest one),
 * moved down until it covers no other node. `w`: the new card's width; `anchor`: the node above.
 * Null when the flow has no placed node yet. */
export function freeSpot(spec: FlowRaw, after: string | null, style: NodeStyle): { x: number; y: number; w: number; anchor: string } | null {
  const names = nodeNames(spec).filter((n) => spec.layout?.[n]);
  if (!names.length) return null;
  const box = (n: string) => ({ ...spec.layout![n], ...nodeSize(spec, n, style) });
  const ib = inputsBox(spec);
  const anchor = after && spec.layout?.[after] ? after
    : names.reduce((a, b) => (box(b).y + box(b).h > box(a).y + box(a).h ? b : a));
  const a = box(anchor);
  const w = nodeSize({ ...spec, agents: { ...spec.agents, "@new": { description: "", prompt: "" } } }, "@new", style).w;
  const p = { x: Math.round(a.x + (a.w - w) / 2), y: Math.round(a.y + a.h + 60) };
  const hits = () => [...names.map(box), ...(ib ? [ib] : [])].some((b) =>
    p.x < b.x + b.w + 20 && b.x < p.x + w + 20 && p.y < b.y + b.h + 20 && b.y < p.y + 160);
  for (let i = 0; i < 50 && hits(); i++) p.y += 80;
  return { ...p, w, anchor };
}

/** Links a node `id` just added with a click after `anchor`: from a step, the new step takes over
 * the anchor's plain links (it goes in between; a stop, an approval or a decision goes beside them,
 * never cutting the flow off); after a human gate, the link holds on "approve" (graph flows). */
export function linkAfter(spec: FlowRaw, kind: PaletteKind, id: string, anchor: string | undefined, approvedLabel: string): void {
  if (!anchor) return;
  const human = spec.gates?.[anchor]?.kind === "human";
  if (!spec.agents[anchor] && !human) return;
  const step = kind === "agent" || kind === "action" || kind === "subflow";
  const plain = (e: { if?: string; when?: string }) => !e.if?.trim() && !e.when?.trim();
  const moved = new Set(!human && step ? (spec.edges ?? []).filter((e) => e.from === anchor && plain(e)).map((e) => e.to) : []);
  const graph = spec.execution === "graph";
  spec.edges = [...(spec.edges ?? []).map((e) => (e.from === anchor && moved.has(e.to) && plain(e) ? { ...e, from: id } : e)),
    human && graph ? { from: anchor, to: id, if: `${anchor}.decision == "approve"`, label: approvedLabel } : { from: anchor, to: id }];
}

/** The placeholder prompts of new steps, in every language (a flow made in one language may be
 * opened in another); the server's blank flow (api/common.py `_blank`) uses the English ones. */
const PLACEHOLDER_PROMPTS = [en, pt, es].flatMap((m) => [m["default.agentPrompt"], m["default.blankPrompt"]]);

/** The server's check plus one of the editor's own: a step that still holds the placeholder prompt
 * is a warning (the status chip, the card badge and Problems all show it). */
export function withPlaceholderWarnings(val: Validation | null, doc: Doc | null, text: (agent: string) => string): Validation | null {
  if (!val || !doc) return val;
  const extra = Object.entries(doc.spec.agents).filter(([, a]) => !a.action && !a.subflow && !a.prompt_file
    && (!a.prompt?.trim() || PLACEHOLDER_PROMPTS.includes(a.prompt.trim())))
    .map(([n]) => ({ loc: `agents.${n}.prompt`, msg: text(n), nodes: [n] }));
  return extra.length ? { ...val, warnings: [...(val.warnings ?? []), ...extra] } : val;
}
